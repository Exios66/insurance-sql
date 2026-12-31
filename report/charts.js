/* Loss Ledger report charts: vanilla SVG, theme tokens from CSS custom properties.
   Helpers (frame, scales, tooltip, table view, nav) are shared with the
   Telematics Risk Model report. Every chart has a hover layer and a table view. */
(function () {
  "use strict";
  const D = window.CASE_DATA, M = window.LedgerMotion;
  const NS = "http://www.w3.org/2000/svg";
  const fmt = (v, d = 2) => (v == null || isNaN(v) ? "–" : Number(v).toFixed(d));
  const pct = (v, d = 0) => (v == null ? "–" : (100 * v).toFixed(d) + "%");

  function el(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs || {}) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function text(parent, x, y, s, cls, anchor) {
    const t = el("text", { x, y, class: cls || "tick", "text-anchor": anchor || "start" }, parent);
    t.textContent = s;
    return t;
  }
  function linear(d0, d1, r0, r1) {
    const f = (v) => r0 + ((v - d0) / (d1 - d0)) * (r1 - r0);
    f.inv = (p) => d0 + ((p - r0) / (r1 - r0)) * (d1 - d0);
    return f;
  }
  function logScale(d0, d1, r0, r1) {
    const a = Math.log(d0), b = Math.log(d1);
    const f = (v) => r0 + ((Math.log(Math.max(v, d0 * 1e-3)) - a) / (b - a)) * (r1 - r0);
    return f;
  }
  function niceTicks(lo, hi, n) {
    const step = Math.pow(10, Math.floor(Math.log10((hi - lo) / n)));
    const err = ((hi - lo) / n) / step;
    const m = err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1;
    const s = m * step, out = [];
    for (let v = Math.ceil(lo / s) * s; v <= hi + 1e-9; v += s) out.push(+v.toFixed(10));
    return out;
  }
  function logTicks(lo, hi) {
    const out = [], mults = Math.log10(hi / lo) > 2.2 ? [1] : Math.log10(hi / lo) > 1.2 ? [1, 3] : [1, 2, 5];
    for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++)
      for (const m of mults) { const v = m * Math.pow(10, e); if (v >= lo * 0.999 && v <= hi * 1.001) out.push(v); }
    return out;
  }
  const narrowHost = (host) => host.getBoundingClientRect().width < 560;
  const short = (v) => (v >= 1 ? +v.toFixed(2) + "" : +v.toPrecision(2) + "");

  /* ---------- frame: svg with plot area, gridlines and axes ---------- */
  function frame(host, opts) {
    const W0 = opts.width || 720, H0 = opts.height || 360;
    const W = Math.max(260, Math.round(host.getBoundingClientRect().width) || W0);
    const H = opts.fixedH || W >= W0 ? H0 : Math.round(Math.max(opts.minH || 220, H0 * Math.min(1, (W / W0) * 1.35)));
    const m = Object.assign({ t: 12, r: 16, b: 44, l: 56 }, opts.margin || {});
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img",
                            "aria-label": opts.aria || "" }, host);
    const g = el("g", {}, svg);
    const px = [m.l, W - m.r], py = [H - m.b, m.t];
    const x = opts.xlog ? logScale(opts.x[0], opts.x[1], px[0], px[1]) : linear(opts.x[0], opts.x[1], px[0], px[1]);
    const y = opts.ylog ? logScale(opts.y[0], opts.y[1], py[0], py[1]) : linear(opts.y[0], opts.y[1], py[0], py[1]);
    const grid = el("g", {}, g);
    const yt = opts.yticks || (opts.ylog ? logTicks(opts.y[0], opts.y[1]) : niceTicks(opts.y[0], opts.y[1], 5));
    for (const v of yt) {
      el("line", { x1: px[0], x2: px[1], y1: y(v), y2: y(v), class: "grid" }, grid);
      text(grid, px[0] - 8, y(v) + 4, opts.yfmt ? opts.yfmt(v) : short(v), "tick", "end");
    }
    if (opts.xticks) for (const [v, s] of opts.xticks) text(grid, x(v), py[0] + 18, s, "tick", "middle");
    el("line", { x1: px[0], x2: px[1], y1: py[0], y2: py[0], class: "axis" }, grid);
    if (opts.xlabel) text(g, (px[0] + px[1]) / 2, H - 6, opts.xlabel, "axis-label", "middle");
    if (opts.ylabel) {
      const t = text(g, 0, 0, opts.ylabel, "axis-label", "middle");
      t.setAttribute("transform", `translate(12 ${(py[0] + py[1]) / 2}) rotate(-90)`);
    }
    return { svg, g, x, y, px, py, W, H };
  }

  /* ---------- tooltip ---------- */
  const tip = document.createElement("div");
  tip.className = "tooltip";
  tip.setAttribute("role", "status");
  document.body.appendChild(tip);
  /* read by pointer, the tooltip announces itself; it is silent while a focused slider says the same */
  let shown = "";
  function showTip(evt, html, silent = false) {
    if (html !== shown) {   // moving within one mark must not say it again
      tip.setAttribute("aria-live", silent ? "off" : "polite");
      tip.innerHTML = shown = html;
      tip.style.display = "block";
    }
    const r = tip.getBoundingClientRect();
    let x = evt.clientX + 14, y = evt.clientY + 14;
    if (x + r.width > window.innerWidth - 8) x = Math.max(8, evt.clientX - r.width - 14);
    if (y + r.height > window.innerHeight - 8) y = evt.clientY - r.height - 14;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }
  function hideTip() { tip.style.display = "none"; shown = ""; }
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") hideTip(); });

  /* ---------- reading a chart by keyboard ---------- */
  /* Each chart is one Tab stop: a slider over its points. Left and Right step one, Page Up and
     Page Down ten, Home and End jump to the ends, and screen readers hear the tooltip's text as
     its value. Nothing inside an image is sure to reach them, so the chart becomes a group with
     its label, and the drawing is hidden. Up and Down follow the drawing: `down` is the step
     Down takes, so in a list it goes to the next row and in a grid one row on. */
  function slider(svg, box, label, count, { read, place, at, hide, down = -1 }) {
    svg.setAttribute("role", "group");
    [...svg.children].forEach((c) => c.setAttribute("aria-hidden", "true"));
    const r = el("rect", Object.assign({ class: "hit", tabindex: 0, role: "slider", "aria-label": label,
      "aria-valuemin": 1, "aria-valuemax": count }, box), svg);
    if (down > 0) r.setAttribute("aria-orientation", "vertical");
    const plain = (html) => html.replace(/<br>/g, ". ").replace(/<[^>]+>/g, "").replace(/ · /g, ", ");
    let cur = 0;
    function set(i) {
      cur = i;
      r.setAttribute("aria-valuenow", i + 1);
      r.setAttribute("aria-valuetext", plain(read(i)));
    }
    function go(i) { set(i); place(i, r); }
    function show() { go(cur); showTip(at(cur, r), read(cur), true); }
    set(0);   // a slider has a value before anyone moves it
    r.addEventListener("focus", show);
    r.addEventListener("blur", () => { hide(); hideTip(); });
    r.addEventListener("keydown", (e) => {
      const last = count - 1, page = down > 0 ? 10 : -10;   // Page Down goes the way Down does
      const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: down, ArrowUp: -down, PageDown: page, PageUp: -page }[e.key];
      let i;
      if (step !== undefined) {
        i = cur + step;
        if (down > 1 && Math.abs(step) === down && (i < 0 || i > last)) i = cur;   // no row that way
        i = Math.max(0, Math.min(last, i));
      } else if (e.key === "Home") i = 0;
      else if (e.key === "End") i = last;
      else return;
      e.preventDefault();
      go(i);
      r.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
      show();
    });
    return { rect: r, go };
  }

  /* marks a pointer reads one at a time; keyboard() then lets the keyboard read them too */
  const marks = new WeakMap();
  function hoverTarget(parent, attrs, html) {
    const t = el("rect", Object.assign({ class: "hit" }, attrs), parent);
    t.addEventListener("mousemove", (e) => showTip(e, html()));
    t.addEventListener("mouseleave", hideTip);
    marks.set(t, html);
    return t;
  }
  /* the slider's rect moves onto the current mark, so its focus ring shows which one is read */
  function keyboard(svg, opts) {
    const all = [...svg.querySelectorAll(".hit")].filter((t) => marks.has(t));
    const box = (i) => Object.fromEntries(["x", "y", "width", "height"].map((k) => [k, all[i].getAttribute(k)]));
    const s = slider(svg, box(0), svg.getAttribute("aria-label") + ". Use the arrow keys to step through it.", all.length,
      Object.assign({
        read: (i) => marks.get(all[i])(),
        place: (i, r) => Object.entries(box(i)).forEach(([k, v]) => { r.setAttribute(k, v); band.setAttribute(k, v); }),
        at: (i, r) => { const b = r.getBoundingClientRect(); return { clientX: b.right, clientY: b.top }; },
        hide() {},
      }, opts));
    s.rect.classList.add("stepper");
    /* a pale band under the ring keeps it visible on the darkest cells */
    const band = el("rect", Object.assign({ class: "ring-band", "aria-hidden": "true" }, box(0)));
    s.rect.before(band);
    all.forEach((t, i) => t.addEventListener("click", (e) => {   // a pointer leaves the keyboard where it chose
      s.go(i);
      s.rect.focus({ preventScroll: true });
      showTip(e, marks.get(t)(), true);
    }));
  }

  /* a box takes a Tab stop only while its content overflows, so the arrow keys can scroll it and
     nobody tabs to one that has nothing to scroll; `named` is set and removed with the stop */
  function tabStop(box, named = {}) {
    const set = { tabindex: "0", ...named };
    const fit = () => {
      const over = box.scrollWidth > box.clientWidth || box.scrollHeight > box.clientHeight;
      if (over !== box.hasAttribute("tabindex"))
        for (const k in set) if (over) box.setAttribute(k, set[k]); else box.removeAttribute(k);
    };
    const watch = new ResizeObserver(fit);
    watch.observe(box);
    if (box.firstElementChild) watch.observe(box.firstElementChild);   // new rows change the table, not its box
    return fit;
  }

  /* ---------- table view ---------- */
  function table(host, head, rows, caption) {
    const det = document.createElement("details");
    det.className = "table-view";
    det.innerHTML = `<summary>Table view${caption ? ": " + caption : ""}</summary>`;
    const tbl = document.createElement("table");
    tbl.innerHTML = "<thead><tr>" + head.map((h) => `<th scope="col">${h}</th>`).join("") + "</tr></thead><tbody>" +
      rows.map((r) => "<tr>" + r.map((c) => `<td>${c}</td>`).join("") + "</tr>").join("") + "</tbody>";
    /* the box that scrolls is a labelled region, which keyboards can scroll too */
    const box = document.createElement("div");
    box.className = "table-scroll";
    box.setAttribute("role", "region");
    const title = host.closest("figure")?.querySelector("figcaption b")?.textContent;
    box.setAttribute("aria-label", [title || "Chart", caption || "data table"].join(": "));
    box.appendChild(tbl);
    det.appendChild(box);
    tabStop(box);
    host.appendChild(det);
  }
  function legend(host, items) {
    const div = document.createElement("div");
    div.className = "legend";
    div.innerHTML = items.map(([cls, s, kind]) =>
      `<span><i class="key ${kind || "line"} ${cls}"></i>${s}</span>`).join("");
    host.appendChild(div);
  }
  function line(g, pts, cls) {
    return el("path", { d: "M" + pts.map((p) => p.join(",")).join("L"), class: "line " + cls }, g);
  }
  function dot(g, x, y, cls, r) { return el("circle", { cx: x, cy: y, r: r || 4.5, class: "dot " + cls }, g); }
  function crosshair(f, xs, fn, label) {
    /* nearest-x crosshair over the whole plot area, by pointer or by keyboard */
    const v = el("line", { y1: f.py[1], y2: f.py[0], class: "crosshair" }, f.g);
    const hide = () => { v.style.display = "none"; };
    hide();
    const s = slider(f.svg, { x: f.px[0], y: f.py[1], width: f.px[1] - f.px[0], height: f.py[0] - f.py[1] }, label, xs.length, {
      read: fn, hide,
      place(i) { v.setAttribute("x1", f.x(xs[i])); v.setAttribute("x2", f.x(xs[i])); v.style.display = ""; },
      at(i) {
        const pt = f.svg.createSVGPoint(); pt.x = f.x(xs[i]); pt.y = f.py[1];
        const p = pt.matrixTransform(f.svg.getScreenCTM());
        return { clientX: p.x, clientY: p.y };
      },
    });
    s.rect.addEventListener("mousemove", (e) => {
      const pt = f.svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
      const loc = pt.matrixTransform(f.svg.getScreenCTM().inverse());
      let best = 0;
      xs.forEach((xv, i) => { if (Math.abs(f.x(xv) - loc.x) < Math.abs(f.x(xs[best]) - loc.x)) best = i; });
      s.go(best);
      showTip(e, fn(best), document.activeElement === s.rect);
    });
    s.rect.addEventListener("mouseleave", () => { hide(); hideTip(); });
  }

  function roundedTop(x, y, w, h, r) {
    r = Math.min(r, w / 2, h);
    return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
  }

  /* ================= Shared formatting ================= */

  const thou = (v) => Math.round(v).toLocaleString("en-US");
  const SHORT = { comauto: "Commercial auto", medmal: "Medical malpractice", othliab: "Other liability",
    ppauto: "Private passenger auto", prodliab: "Product liability", wkcomp: "Workers' comp", all: "All lines" };
  function roundedRight(x, y, w, h, r) {
    r = Math.min(r, w, h / 2);
    return `M${x},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h - r}Q${x + w},${y + h} ${x + w - r},${y + h}H${x}Z`;
  }
  function stat(parent, value, label, cls) {
    const d = document.createElement("div"); d.className = "stat";
    d.innerHTML = `<div class="stat-v ${cls || ""}">${value}</div><div class="stat-k">${label}</div>`;
    parent.appendChild(d);
  }

  /* ================= Funnel: books left after each quality rule ================= */
  /* rules after the first read as continuations ("and positive ..."): show them as "+ positive ..." */
  const ruleLabel = (rule) => rule.startsWith("and ") ? "+ " + rule.slice(4) : rule;
  function funnel(host) {
    const rows = D.funnel, max = rows[0].triangles;
    const W = Math.max(280, Math.round(host.getBoundingClientRect().width) || 720);
    const rowH = 50, padR = 96, H = rows.length * rowH + 8;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img",
      "aria-label": "Books remaining after each data-quality rule" }, host);
    const x = linear(0, max, 0, W - padR);
    rows.forEach((r, i) => {
      const y = i * rowH + 4, prev = i ? rows[i - 1].triangles : null;
      text(svg, 0, y + 14, ruleLabel(r.rule), "tick");
      el("path", { d: roundedRight(0, y + 22, Math.max(2, x(r.triangles)), 16, 4), class: "bar s1" }, svg);
      const t = text(svg, x(r.triangles) + 8, y + 35, String(r.triangles), "direct");
      if (prev != null) {
        const s = el("tspan", { class: "tick", dx: 6 }, t);
        s.textContent = `−${prev - r.triangles}`;
      }
      hoverTarget(svg, { x: 0, y, width: W, height: rowH - 4 }, () =>
        `<b>${ruleLabel(r.rule)}</b><br>${r.triangles} books remain` +
        (prev != null ? `<br>${prev - r.triangles} removed by this rule` : ""));
    });
    keyboard(svg, { down: 1 });
    table(host, ["Step", "Rule", "Books remaining", "Removed"],
      rows.map((r, i) => [r.step, r.rule, r.triangles, i ? rows[i - 1].triangles - r.triangles : "–"]));
  }

  /* ================= Triangle: one book, known vs future, projection vs actual ================= */
  function triangle(host) {
    const books = D.examples, VY = D.valuationYear;
    let current = 0;
    const ctl = document.createElement("div"); ctl.className = "controls";
    ctl.innerHTML = `<span class="ctl-label">Book</span>` + books.map((b, i) =>
      `<button type="button" data-i="${i}" aria-pressed="${i === 0}">${b.company_name}</button>`).join("");
    host.appendChild(ctl);
    legend(host, [["seq", `Known at the end of ${VY}`, "seq"], ["", "In the future (hatched)", "hatch"]]);
    const area = document.createElement("div"); host.appendChild(area);
    const scale = document.createElement("div"); scale.className = "scale-legend";
    scale.innerHTML = `Share of the accident year's final paid <span>0%</span><span class="ramp"></span><span>100%</span>`;
    host.appendChild(scale);
    const verdict = document.createElement("div"); verdict.className = "verdict"; host.appendChild(verdict);
    const tableHost = document.createElement("div"); host.appendChild(tableHost);
    const live = document.createElement("p"); live.className = "sr-only"; live.setAttribute("aria-live", "polite");
    host.appendChild(live);

    function draw() {
      const b = books[current];
      const before = [...verdict.querySelectorAll(".stat-v")].map((v) => v.textContent);
      area.innerHTML = ""; verdict.innerHTML = ""; tableHost.innerHTML = "";
      /* the enlarged view scales a fixed drawing, so it must not be redrawn at the scaled width */
      const W = +host.dataset.width || Math.max(280, Math.round(area.getBoundingClientRect().width) || 720);
      const narrow = W < 560, left = narrow ? 40 : 52, top = 22;
      const cs = Math.min(44, Math.floor((W - left - 4) / 10)), H = top + cs * 10 + 6;
      const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img",
        "aria-label": `Paid-loss triangle for ${b.company_name}, known and future cells` }, area);
      const uid = "hatch" + current;
      const defs = el("defs", {}, svg);
      const pat = el("pattern", { id: uid, width: 6, height: 6, patternUnits: "userSpaceOnUse",
        patternTransform: "rotate(45)" }, defs);
      el("line", { x1: 0, y1: 0, x2: 0, y2: 6, class: "hatch-line" }, pat);
      const years = [...new Set(b.cells.map((c) => c.accident_year))].sort();
      const final = {};
      b.cells.forEach((c) => { if (c.dev_lag === 10) final[c.accident_year] = c.actual_paid; });
      for (let k = 1; k <= 10; k++)
        text(svg, left + (k - 0.5) * cs, 14, narrow ? String(k) : (k === 1 ? "Yr 1" : String(k)), "tick small", "middle");
      years.forEach((ay, r) => text(svg, left - 6, top + (r + 0.5) * cs + 4, narrow ? "’" + String(ay).slice(2) : ay, "tick small", "end"));
      b.cells.forEach((c) => {
        const r = years.indexOf(c.accident_year), x = left + (c.dev_lag - 1) * cs, y = top + r * cs;
        const v = Math.max(0, Math.min(1, c.actual_paid / final[c.accident_year]));
        const rect = el("rect", { x, y, width: cs, height: cs, rx: 3, class: "cell seq" }, svg);
        rect.style.setProperty("--v", v.toFixed(3));
        if (!c.is_known) el("rect", { x: x + 1, y: y + 1, width: cs - 2, height: cs - 2, rx: 3, fill: `url(#${uid})` }, svg);
        hoverTarget(svg, { x, y, width: cs, height: cs }, () => {
          const head = `<b>Accident year ${c.accident_year}, development year ${c.dev_lag}</b><br>`;
          if (c.is_known) return head + `Known: ${thou(c.actual_paid)} paid to date`;
          const diff = c.projected_paid / c.actual_paid - 1;
          return head + `Chain-ladder projection: ${thou(c.projected_paid)}<br>Actually paid: ${thou(c.actual_paid)}` +
            `<br>Projection ${diff >= 0 ? "high" : "low"} by ${Math.abs(100 * diff).toFixed(1)}%`;
        });
      });
      /* the valuation diagonal: a staircase between known and future cells */
      let d = `M${left + 10 * cs},${top}`;
      years.forEach((ay, r) => {
        const known = Math.min(10, VY - ay + 1), xk = left + known * cs;
        d += `H${xk}V${top + (r + 1) * cs}`;
      });
      el("path", { d, class: "refline", fill: "none" }, svg);

      keyboard(svg, { down: 10 });   // ten development years to a row

      const inside = b.actual_reserve >= b.reserve_p02_5 && b.actual_reserve <= b.reserve_p97_5;
      const where = inside ? "Inside" : (b.actual_reserve < b.reserve_p02_5 ? "Below" : "Above");
      stat(verdict, thou(b.estimated_reserve), `Estimated reserve, ${VY} ($000)`);
      stat(verdict, `${thou(b.reserve_p02_5)}–${thou(b.reserve_p97_5)}`, "95% interval (Mack, lognormal)");
      stat(verdict, thou(b.actual_reserve), "Actually paid afterwards ($000)");
      stat(verdict, `${where} the interval`, `PIT ${b.pit.toFixed(2)}, coefficient of variation ${(100 * b.mack_cv).toFixed(1)}%`,
        inside ? "hit-ok" : "miss");
      /* choosing another book turns each figure into the next one */
      if (before.length) verdict.querySelectorAll(".stat-v").forEach((v, i) => M.morph(v, v.textContent, before[i]));
      table(tableHost, ["From year", "Estimated factor", `Realized after ${VY}`, "Difference"],
        b.factors.map((f) => [`${f.from_lag} → ${f.from_lag + 1}`, f.dev_factor.toFixed(4),
          f.realized_factor == null ? "–" : f.realized_factor.toFixed(4),
          f.realized_factor == null ? "–" : (f.realized_factor - f.dev_factor >= 0 ? "+" : "−") +
            Math.abs(f.realized_factor - f.dev_factor).toFixed(4)]),
        `${b.company_name}, development factors estimated in ${VY} and realized afterwards`);
      live.textContent = `Showing ${b.company_name}. Actual outcome ${where.toLowerCase()} the 95% interval.`;
    }
    ctl.addEventListener("click", (e) => {
      const btn = e.target.closest("button"); if (!btn) return;
      current = +btn.dataset.i;
      ctl.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === btn)));
      draw();
    });
    draw();
  }

  /* ================= Intervals: every book, sorted by interval width ================= */
  function intervals(host) {
    const books = D.books.map((b) => ({ id: b[0], name: b[1], lob: b[2], est: b[3], act: b[4], lo: b[5], hi: b[6],
      cv: b[7], pit: b[8], rank: b[9] })).sort((a, b) => a.rank - b.rank); /* the warehouse's order */
    const n = books.length, Y0 = 0.1, Y1 = 10;
    const clamp = (v) => Math.max(Y0, Math.min(Y1, v));
    legend(host, [["in", "Actual, inside its 95% interval", "dot"], ["out", "Actual, outside", "ring"],
      ["", "95% interval", "line"]]);
    host.querySelector(".legend .key.dot.in").style.background = "var(--s1)";
    host.querySelector(".legend .key.line").style.background = "var(--axis)";
    const f = frame(host, { width: 760, height: 400, minH: 300, x: [-2, n + 1], y: [Y0, Y1], ylog: true,
      yticks: [0.1, 0.2, 0.5, 1, 2, 5, 10], yfmt: (v) => v + "×", margin: { t: 44, l: 52, b: 34 },
      ylabel: "Actual ÷ estimate", xlabel: host.getBoundingClientRect().width < 560 ? "Books: narrowest interval → widest" : "Books, from the narrowest interval to the widest",
      aria: "Actual reserve against the 95% interval for every book, sorted by interval width" });
    el("line", { x1: f.px[0], x2: f.px[1], y1: f.y(1), y2: f.y(1), class: "refline" }, f.g);
    const narrow = f.W < 560;
    /* quarters by interval width, labelled with their coverage; each band holds the books
       the warehouse put in it (ntile(4) sizes, not n / 4), so its label matches its books */
    let start = 0;
    D.width.forEach((w, i) => {
      const a = start, b = start + w.triangles - 1, xm = (f.x(a) + f.x(b)) / 2;
      start += w.triangles;
      if (i) el("line", { x1: f.x(a - 0.5), x2: f.x(a - 0.5), y1: f.py[1] - 40, y2: f.py[0], class: "band-sep" }, f.g);
      text(f.g, xm, f.py[1] - 26, narrow ? pct(w.coverage_95) : `${pct(w.coverage_95)} inside`, "band-label", "middle");
      text(f.g, xm, f.py[1] - 11, narrow ? (i === 3 ? "widest" : `CV ≤${pct(w.max_mack_cv)}`) : (i === 0 ? "narrowest quarter" : i === 3 ? "widest quarter" : `quarter ${i + 1}`), "band-sub", "middle");
    });
    const ints = el("g", {}, f.g), marks = el("g", {}, f.g);
    let off = 0;
    books.forEach((b, i) => {
      const x = f.x(i), inside = b.pit >= 0.025 && b.pit <= 0.975;
      el("line", { x1: x, x2: x, y1: f.y(clamp(b.lo / b.est)), y2: f.y(clamp(b.hi / b.est)),
        class: "interval" + (inside ? "" : " miss") }, ints);
      const r = b.act / b.est, rc = clamp(r);
      if (r !== rc || r <= 0) off++;
      if (r !== rc || r <= 0) {
        const y = f.y(rc), s = rc === Y1 ? -1 : 1;
        el("path", { d: `M${x - 3.5},${y}L${x + 3.5},${y}L${x},${y - 6 * s}Z`, class: "edge" }, marks);
      } else if (inside) el("circle", { cx: x, cy: f.y(r), r: narrow ? 1.6 : 2.2, class: "dot in" }, marks);
      else el("circle", { cx: x, cy: f.y(r), r: narrow ? 2.2 : 3, class: "ring out" }, marks);
    });
    text(f.g, f.px[1], f.y(1) - 6, "estimate", "ref-label halo", "end");
    crosshair(f, books.map((_, i) => i), (i) => {
      const b = books[i], inside = b.pit >= 0.025 && b.pit <= 0.975;
      return `<b>${b.name}</b><br>${SHORT[b.lob]}<br>Estimate ${thou(b.est)} · interval ${thou(b.lo)}–${thou(b.hi)}` +
        `<br>Actual ${thou(b.act)} · ${inside ? "inside" : (b.pit < 0.025 ? "below" : "above")} · PIT ${b.pit.toFixed(2)}` +
        `<br>Coefficient of variation ${(100 * b.cv).toFixed(1)}%`;
    }, "Books, from the narrowest interval to the widest. Use the arrow keys to step through them.");
    const note = document.createElement("p"); note.className = "chart-note";
    note.textContent = `${off} books whose actual reserve was outside 0.1× to 10× the estimate (including zero or negative, when recoveries exceeded payments) are drawn as triangles at the edge.`;
    host.appendChild(note);
    table(host, ["Quarter by interval width", "Books", "CV range", "In 95% interval", "In 50% interval", "Above", "Below"],
      D.width.map((w) => [w.width_quartile, w.triangles, `${pct(w.min_mack_cv, 1)}–${pct(w.max_mack_cv, 1)}`,
        pct(w.coverage_95), pct(w.coverage_50), pct(w.share_above_95), pct(w.share_below_95)]),
      "coverage by quarter of interval width; per-book results are in results/backtest_by_triangle.csv");
  }

  /* ================= PIT histogram ================= */
  function pit(host) {
    // data-source names another histogram in CASE_DATA (the reported-incurred scoreboard)
    const rows = D[host.dataset.source || "pit"], total = rows.reduce((s, r) => s + r.triangles, 0), expect = total / rows.length;
    const ymax = Math.max(...rows.map((r) => r.triangles)) * 1.12;
    const f = frame(host, { width: 720, height: 300, minH: 240, x: [-0.5, 9.5], y: [0, ymax],
      xticks: Array.from({ length: 11 }, (_, i) => [i - 0.5, f2(i / 10)]), margin: { b: 44, l: 48, r: 20 },
      ylabel: "Books", xlabel: "Where the actual landed in the predicted distribution (PIT)",
      aria: "Histogram of PIT values in ten bins against a flat calibrated reference" });
    function f2(v) { return v.toFixed(1); }
    const bw = (f.x(1) - f.x(0)) - 4;
    rows.forEach((r, i) => {
      const x0 = f.x(i) - bw / 2, y0 = f.y(r.triangles);
      el("path", { d: roundedTop(x0, y0, bw, f.py[0] - y0, 4), class: "bar s1" }, f.g);
      hoverTarget(f.g, { x: x0 - 2, y: f.py[1], width: bw + 4, height: f.py[0] - f.py[1] }, () =>
        `<b>PIT ${(r.decile / 10).toFixed(1)}–${((r.decile + 1) / 10).toFixed(1)}</b><br>${r.triangles} books` +
        `<br>${Math.round(expect)} expected if calibrated`);
    });
    el("line", { x1: f.px[0], x2: f.px[1], y1: f.y(expect), y2: f.y(expect), class: "refline" }, f.g);
    text(f.g, f.x(4.5), f.y(expect) - 7, `${Math.round(expect)} per bar if calibrated`, "ref-label halo", "middle");
    keyboard(f.svg);
    table(host, ["PIT range", "Books", "Expected if calibrated"],
      rows.map((r) => [`${(r.decile / 10).toFixed(1)}–${((r.decile + 1) / 10).toFixed(1)}`, r.triangles, expect.toFixed(1)]));
  }

  /* ================= Coverage by line: two dot-plot panels ================= */
  function coverage(host) {
    const lines = D.byLob.filter((r) => r.lob !== "all").sort((a, b) => b.coverage_95 - a.coverage_95);
    const rows = [...lines, D.byLob.find((r) => r.lob === "all")];
    const wrap = document.createElement("div"); wrap.className = "multiples two"; host.appendChild(wrap);
    [["coverage_95", 0.95, "95% intervals"], ["coverage_50", 0.5, "50% intervals"]].forEach(([key, nominal, title]) => {
      const cell = document.createElement("div"); wrap.appendChild(cell);
      const pt = document.createElement("p"); pt.className = "panel-title"; pt.textContent = title; cell.appendChild(pt);
      const W = Math.max(260, Math.round(cell.getBoundingClientRect().width) || 360);
      const labelW = Math.min(196, Math.round(W * 0.52)), rowH = 30, top = 8, H = top + rows.length * rowH + 30;
      const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img",
        "aria-label": `Share of outcomes inside ${title} by line of business` }, cell);
      const x = linear(0, 1, labelW, W - 14), y0 = top + rows.length * rowH;
      [0, 0.25, 0.5, 0.75, 1].forEach((v) => {
        el("line", { x1: x(v), x2: x(v), y1: top, y2: y0, class: "grid" }, svg);
        text(svg, x(v), y0 + 16, pct(v), "tick small", "middle");
      });
      el("line", { x1: x(nominal), x2: x(nominal), y1: top - 4, y2: y0, class: "refline" }, svg);
      text(svg, x(nominal) - 4, H - 2, `promised ${pct(nominal)}`, "ref-label", "end");
      rows.forEach((r, i) => {
        const y = top + (i + 0.5) * rowH, total = r.lob === "all";
        if (total) el("line", { x1: 0, x2: W, y1: y - rowH / 2, y2: y - rowH / 2, class: "axis" }, svg);
        const t = text(svg, labelW - 10, y + 4, `${SHORT[r.lob]} (${r.triangles})`, total ? "direct" : "tick", "end");
        el("line", { x1: x(r[key]), x2: x(nominal), y1: y, y2: y, class: "connector" }, svg);
        el("circle", { cx: x(r[key]), cy: y, r: total ? 6 : 4.5, class: "dot " + (total ? "total" : "s1") }, svg);
        if (total) text(svg, x(r[key]) - 10, y + 4, pct(r[key]), "direct halo", "end");
        hoverTarget(svg, { x: 0, y: y - rowH / 2, width: W, height: rowH }, () =>
          `<b>${D.lobNames[r.lob]}</b><br>${pct(r[key])} of outcomes inside the ${title.replace(" intervals", "")} interval` +
          `<br>${r.triangles} books · ${pct(r.share_above_95)} above, ${pct(r.share_below_95)} below the 95% interval` +
          `<br>Median estimate ${signedPct(r.median_error_pct_of_reserve)} against the outcome`);
      });
      keyboard(svg, { down: 1 });
    });
    table(host, ["Line of business", "Books", "In 95% interval", "In 50% interval", "Above 95%", "Below 95%", "Median error, % of reserve (+ ran over)"],
      rows.map((r) => [D.lobNames[r.lob], r.triangles, pct(r.coverage_95), pct(r.coverage_50), pct(r.share_above_95),
        pct(r.share_below_95), signedPct(r.median_error_pct_of_reserve)]));
  }

  /* ================= Coverage by method: two dot-plot panels ================= */
  function methods(host) {
    // data-methods lists the methods to show, in order; every method if absent
    const pick = host.dataset.methods ? host.dataset.methods.split(",") : null;
    const rows = pick ? pick.map((m) => D.methods.find((r) => r.method === m)) : D.methods;
    const wrap = document.createElement("div"); wrap.className = "multiples two"; host.appendChild(wrap);
    [["coverage_95", 0.95, "95% intervals"], ["coverage_50", 0.5, "50% intervals"]].forEach(([key, nominal, title]) => {
      const cell = document.createElement("div"); wrap.appendChild(cell);
      const pt = document.createElement("p"); pt.className = "panel-title"; pt.textContent = title; cell.appendChild(pt);
      const W = Math.max(260, Math.round(cell.getBoundingClientRect().width) || 360);
      const labelW = Math.min(196, Math.round(W * 0.52)), rowH = 34, top = 8, H = top + rows.length * rowH + 30;
      const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img",
        "aria-label": `Share of outcomes inside ${title} by method` }, cell);
      const x = linear(0, 1, labelW, W - 14), y0 = top + rows.length * rowH;
      [0, 0.25, 0.5, 0.75, 1].forEach((v) => {
        el("line", { x1: x(v), x2: x(v), y1: top, y2: y0, class: "grid" }, svg);
        text(svg, x(v), y0 + 16, pct(v), "tick small", "middle");
      });
      el("line", { x1: x(nominal), x2: x(nominal), y1: top - 4, y2: y0, class: "refline" }, svg);
      text(svg, x(nominal) - 4, H - 2, `promised ${pct(nominal)}`, "ref-label", "end");
      rows.forEach((r, i) => {
        const y = top + (i + 0.5) * rowH;
        text(svg, labelW - 10, y + 4, D.methodNames[r.method], "tick", "end");
        el("line", { x1: x(r[key]), x2: x(nominal), y1: y, y2: y, class: "connector" }, svg);
        el("circle", { cx: x(r[key]), cy: y, r: 5, class: "dot s1" }, svg);
        text(svg, x(r[key]) - 10, y + 4, pct(r[key]), "direct halo", "end");
        hoverTarget(svg, { x: 0, y: y - rowH / 2, width: W, height: rowH }, () =>
          `<b>${D.methodNames[r.method]}</b><br>${pct(r[key])} of outcomes inside the ${title.replace(" intervals", "")} interval` +
          `<br>${pct(r.share_above_95)} above, ${pct(r.share_below_95)} below the 95% interval` +
          `<br>Mean interval score ${r.mean_interval_score_95.toFixed(2)} per unit of premium (lower is better)`);
      });
      keyboard(svg, { down: 1 });
    });
    table(host, ["Method", "Books", "In 95% interval", "In 50% interval", "Above 95%", "Below 95%", "Mean 95% interval score per unit of premium"],
      rows.map((r) => [D.methodNames[r.method], r.triangles, pct(r.coverage_95), pct(r.coverage_50), pct(r.share_above_95),
        pct(r.share_below_95), r.mean_interval_score_95.toFixed(3)]));
  }

  /* ================= Pricing (the French motor case, pricing.html) ================= */

  /* Relativities: one small panel per factor. Ring = one-way (the level's own frequency
     against the base level's); dot = minimum-bias, with every other factor held fixed.
     Log scale, so 0.5 and 2 sit equally far from 1. */
  function relativities(host) {
    const rows = D.relativities, factors = D.factorOrder;
    const lo = Math.min(...rows.map((r) => Math.min(r.relativity, r.one_way_relativity))) * 0.85;
    const hi = Math.max(...rows.map((r) => Math.max(r.relativity, r.one_way_relativity))) * 1.15;
    legend(host, [["s2", "One factor at a time (one-way)", "ring"], ["s1", "All seven together (minimum bias)", "dot"]]);
    const wrap = document.createElement("div"); wrap.className = "multiples two"; host.appendChild(wrap);
    const ticks = [0.5, 1, 2, 4].filter((v) => v >= lo && v <= hi);
    for (const factor of factors) {
      const levels = rows.filter((r) => r.factor === factor).sort((a, b) => a.level_order - b.level_order);
      const cell = document.createElement("div"); wrap.appendChild(cell);
      const pt = document.createElement("p"); pt.className = "panel-title"; pt.textContent = D.factorLabels[factor]; cell.appendChild(pt);
      const W = Math.max(260, Math.round(cell.getBoundingClientRect().width) || 360);
      const labelW = 64, rowH = 24, top = 6, H = top + levels.length * rowH + 24;
      const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img",
        "aria-label": `Claim-frequency relativities by ${D.factorLabels[factor]}, one-way and minimum-bias` }, cell);
      const x = logScale(lo, hi, labelW, W - 12), y0 = top + levels.length * rowH;
      ticks.forEach((v) => {
        el("line", { x1: x(v), x2: x(v), y1: top, y2: y0, class: v === 1 ? "refline" : "grid" }, svg);
        text(svg, x(v), y0 + 16, "×" + v, "tick small", "middle");
      });
      levels.forEach((r, i) => {
        const y = top + (i + 0.5) * rowH;
        text(svg, labelW - 8, y + 4, r.level + (r.is_base ? " *" : ""), "tick", "end");
        el("line", { x1: x(r.one_way_relativity), x2: x(r.relativity), y1: y, y2: y, class: "connector" }, svg);
        el("circle", { cx: x(r.relativity), cy: y, r: 4.5, class: "dot s1" }, svg);
        el("circle", { cx: x(r.one_way_relativity), cy: y, r: 4.5, class: "ring s2" }, svg);
        hoverTarget(svg, { x: 0, y: y - rowH / 2, width: W, height: rowH }, () =>
          `<b>${D.factorLabels[factor]}: ${r.level}</b>${r.is_base ? " (base level)" : ""}` +
          `<br>Minimum bias ×${fmt(r.relativity, 3)} · one-way ×${fmt(r.one_way_relativity, 3)}` +
          `<br>${thou(r.exposure)} car-years, ${thou(r.claims)} claims in training`);
      });
      keyboard(svg, { down: 1 });
    }
    table(host, ["Factor", "Level", "Training car-years", "Claims", "One-way relativity", "Minimum-bias relativity"],
      factors.flatMap((f) => rows.filter((r) => r.factor === f).sort((a, b) => a.level_order - b.level_order)
        .map((r) => [D.factorLabels[f], r.level + (r.is_base ? " (base)" : ""), thou(r.exposure), thou(r.claims),
          fmt(r.one_way_relativity, 3), fmt(r.relativity, 3)])),
      "relativities to each factor's base level, the level with the most exposure (starred in the chart)");
  }

  /* Credibility: each region's own training frequency (ring) pulled towards the
     collective frequency (line) by 1 - Z; the dot is the credibility estimate. */
  function credibility(host) {
    const C = D.credibility, rows = C.regions_by_exposure;
    const freqs = rows.flatMap((r) => [r.own_frequency, r.credibility_frequency]);
    const lo = Math.min(...freqs) * 0.92, hi = Math.max(...freqs) * 1.06;
    legend(host, [["s2", "Region's own frequency", "ring"], ["s1", "Credibility estimate", "dot"], ["ink", "Collective frequency", "line"]]);
    const W = Math.max(280, Math.round(host.getBoundingClientRect().width) || 720);
    /* on a narrow screen the label drops the exposure, which the table view and tooltip keep */
    const narrow = W < 480;
    const labelW = narrow ? 96 : Math.min(190, Math.round(W * 0.36)), rowH = 24, top = 8, H = top + rows.length * rowH + 42;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img",
      "aria-label": "Each region's claim frequency, its own against the credibility estimate, smallest region first" }, host);
    const x = linear(lo, hi, labelW, W - 16), y0 = top + rows.length * rowH;
    niceTicks(lo, hi, narrowHost(host) ? 3 : 5).forEach((v) => {
      el("line", { x1: x(v), x2: x(v), y1: top, y2: y0, class: "grid" }, svg);
      text(svg, x(v), y0 + 16, v.toFixed(2), "tick small", "middle");
    });
    el("line", { x1: x(C.collective_frequency), x2: x(C.collective_frequency), y1: top - 4, y2: y0, class: "refline" }, svg);
    rows.forEach((r, i) => {
      const y = top + (i + 0.5) * rowH;
      text(svg, labelW - 10, y + 4, narrow ? `${r.region} · Z ${fmt(r.credibility, 2)}`
        : `${r.region} · ${thou(r.exposure)} · Z ${fmt(r.credibility, 2)}`, "tick", "end");
      el("line", { x1: x(r.own_frequency), x2: x(r.credibility_frequency), y1: y, y2: y, class: "connector" }, svg);
      el("circle", { cx: x(r.credibility_frequency), cy: y, r: 4.5, class: "dot s1" }, svg);
      el("circle", { cx: x(r.own_frequency), cy: y, r: 4.5, class: "ring s2" }, svg);
      hoverTarget(svg, { x: 0, y: y - rowH / 2, width: W, height: rowH }, () =>
        `<b>Region ${r.region}</b><br>${thou(r.exposure)} car-years, ${thou(r.claims)} claims in training` +
        `<br>Own ${fmt(r.own_frequency, 4)} · credibility ${fmt(r.credibility_frequency, 4)}` +
        `<br>Z = ${fmt(r.credibility, 3)}: ${pct(r.credibility)} weight on its own experience`);
    });
    text(svg, W - 16, H - 2, "claims per car-year", "tick small", "end");
    keyboard(svg, { down: 1 });
    table(host, ["Region", "Training car-years", "Claims", "Own frequency", "Z", "Credibility estimate"],
      rows.map((r) => [r.region, thou(r.exposure), thou(r.claims), fmt(r.own_frequency, 4), fmt(r.credibility, 3),
        fmt(r.credibility_frequency, 4)]),
      `smallest region first; collective frequency ${fmt(C.collective_frequency, 4)}`);
  }

  /* Lorenz: cumulative share of claims against cumulative share of exposure, cheapest
     predicted risk first. The diagonal is a plan that cannot rank at all. */
  function lorenz(host) {
    const plans = D.lorenzPlans;
    const f = frame(host, { width: 560, height: 420, minH: 300, fixedH: false, x: [0, 1], y: [0, 1],
      xticks: [0, 0.25, 0.5, 0.75, 1].map((v) => [v, pct(v)]), yfmt: (v) => pct(v), margin: { l: 52, b: 46, r: 20 },
      xlabel: narrowHost(host) ? "Share of car-years, cheapest first" : "Share of hold-out car-years, lowest predicted frequency first",
      ylabel: "Share of hold-out claims",
      aria: "Ordered Lorenz curves of the rating plans on the hold-out sample, with the diagonal of a plan that cannot rank" });
    el("line", { x1: f.x(0), y1: f.y(0), x2: f.x(1), y2: f.y(1), class: "refline" }, f.g);
    const angle = Math.atan2(f.y(0) - f.y(1), f.x(1) - f.x(0)) * 180 / Math.PI;
    const lx = f.x(0.36), ly = f.y(0.36) - 8;
    text(f.g, lx, ly, "no ranking (Gini 0)", "ref-label halo", "middle").setAttribute("transform", `rotate(${-angle} ${lx} ${ly})`);
    plans.forEach((p) => line(f.g, D.lorenz[p.plan].map(([a, b]) => [f.x(a), f.y(b)]), p.cls));
    legend(host, plans.map((p) => [p.cls, `${p.label} (Gini ${fmt(p.gini, 3)})`, "line"]));
    const xs = D.lorenz[plans[0].plan].map(([a]) => a);
    /* the curve is straight between its points (ties are grouped), so read it by interpolating */
    const at = (pts, xv) => {
      const j = pts.findIndex((q) => q[0] >= xv - 1e-12);
      if (j < 0) return pts[pts.length - 1][1];
      if (j === 0) return pts[0][1];
      const [a, b] = [pts[j - 1], pts[j]];
      return b[0] - a[0] < 1e-12 ? b[1] : a[1] + (b[1] - a[1]) * (xv - a[0]) / (b[0] - a[0]);
    };
    crosshair(f, xs, (i) => `<b>Cheapest ${pct(xs[i])} of car-years</b>` +
      plans.map((p) => `<br>${p.label}: ${pct(at(D.lorenz[p.plan], xs[i]), 1)} of claims`).join(""),
      "Lorenz curves: use arrow keys to move along the share of car-years");
    table(host, ["Share of car-years", ...plans.map((p) => p.label + ": share of claims")],
      [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1].map((v) =>
        [pct(v), ...plans.map((p) => pct(at(D.lorenz[p.plan], v), 1))]),
      "each curve read at every tenth of car-years");
  }

  /* ================= The SQL patterns ledger (SYNTHETIC, ledger.html) ================= */

  const day = (iso) => Date.parse(iso + "T00:00:00Z") / 864e5;
  const dateLabel = (iso, withYear) => new Date(iso + "T00:00:00Z").toLocaleDateString("en-GB",
    Object.assign({ day: "numeric", month: "short", timeZone: "UTC" }, withYear ? { year: "numeric" } : {}));
  const eur = (v) => Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const millions = (v) => (v / 1e6).toFixed(v >= 1e7 ? 0 : 1) + "m";

  /* As of each quarter end: claims open, and the case reserve they hold. Two measures,
     so two panels, each with its own axis and a crosshair over the quarter ends. */
  function asof(host) {
    const rows = D.asOf, xs = rows.map((_, i) => i);
    const wrap = document.createElement("div"); wrap.className = "multiples two"; host.appendChild(wrap);
    const yearTicks = rows.map((r, i) => [i, r.valuation_date]).filter(([, d]) => d.endsWith("-12-31"))
      .map(([i, d]) => [i, "Dec \u2019" + d.slice(2, 4)]);
    [["claims_open", "Claims open", (v) => thou(v), "Claims open at the quarter end"],
     ["case_reserve", "Case reserve held, euros", millions, "Case reserve held at the quarter end"]].forEach(([key, title, yfmt, aria]) => {
      const cell = document.createElement("div"); wrap.appendChild(cell);
      const pt = document.createElement("p"); pt.className = "panel-title"; pt.textContent = title; cell.appendChild(pt);
      const ymax = Math.max(...rows.map((r) => r[key])) * 1.1;
      const f = frame(cell, { width: 420, height: 240, minH: 200, fixedH: true, x: [-0.5, rows.length - 0.5], y: [0, ymax],
        xticks: yearTicks, yfmt, margin: { l: 52, b: 30, r: 12 }, aria: aria + ", every quarter from 2005 to 2009" });
      line(f.g, rows.map((r, i) => [f.x(i), f.y(r[key])]), "s1");
      crosshair(f, xs, (i) => `<b>${dateLabel(rows[i].valuation_date, true)}</b><br>${thou(rows[i].claims_reported)} claims reported` +
        `<br>${thou(rows[i].claims_open)} open<br>Case reserve ${eur(rows[i].case_reserve)}<br>Paid to date ${eur(rows[i].paid_to_date)}`,
        aria + ": use arrow keys to move between quarter ends");
    });
    table(host, ["Quarter end", "Claims reported", "Open", "Paid to date", "Case reserve", "Incurred"],
      rows.map((r) => [r.valuation_date, thou(r.claims_reported), thou(r.claims_open), eur(r.paid_to_date),
        eur(r.case_reserve), eur(r.incurred)]), "every quarter end, euros");
  }

  /* One claim's life: its status versions as a band (open filled, closed hatched), paid
     to date and the case reserve as step lines, and the quarter ends at which the as-of
     join reads it. */
  function timeline(host) {
    const E = D.example, v = E.versions, t = E.transactions, a = E.asOf;
    const start = day(E.claim.report_date) - 7, end = Math.max(day(a[a.length - 1].valuation_date), day(E.claim.closed_date)) + 10;
    const balances = [];
    let paid = 0, reserve = 0;
    t.forEach((r) => { if (r.transaction_type === "payment") paid += r.amount; else reserve += r.amount;
      const last = balances[balances.length - 1];
      if (last && last.d === r.transaction_date) { last.paid = paid; last.reserve = reserve; }
      else balances.push({ d: r.transaction_date, paid, reserve }); });
    const ymax = Math.max(...balances.map((b) => Math.max(b.paid, b.reserve))) * 1.12;
    legend(host, [["s1", "Paid to date", "line"], ["s2", "Case reserve", "line"], ["s1", "Open", "box"], ["", "Closed", "hatch-closed"]]);
    const narrow = narrowHost(host);
    const f = frame(host, { width: 720, height: 330, minH: 280, x: [start, end], y: [0, ymax],
      margin: { t: 54, l: 56, b: 34, r: 16 }, yfmt: (y) => thou(y),
      aria: `Claim ${E.claim.claim_id}: status versions, paid to date and case reserve, with the quarter ends read by the as-of join` });
    /* the status band, above the plot; a closed version is hatched */
    const pat = el("pattern", { id: "closed-hatch", patternUnits: "userSpaceOnUse", width: 5, height: 5,
      patternTransform: "rotate(45)" }, el("defs", {}, f.svg));
    el("line", { x1: 0, y1: 0, x2: 0, y2: 5, class: "hatch-stroke" }, pat);
    const bandY = 8, bandH = 22, gap = 2;
    v.forEach((r) => {
      const x0 = f.x(day(r.valid_from)) + gap / 2, x1 = f.x(r.valid_to ? day(r.valid_to) : end) - gap / 2;
      if (r.status === "open") el("path", { d: roundedTop(x0, bandY, x1 - x0, bandH, 4), class: "bar s1" }, f.g);
      else el("rect", { x: x0, y: bandY, width: x1 - x0, height: bandH, class: "band-closed" }, f.g);
      const label = r.status === "open" ? `Adjuster ${r.adjuster_id}` : "closed";
      if (x1 - x0 > (narrow ? 48 : 70)) text(f.g, (x0 + x1) / 2, bandY + 15, label, r.status === "open" ? "band-on" : "band-off", "middle");
      hoverTarget(f.g, { x: x0, y: bandY, width: Math.max(4, x1 - x0), height: bandH }, () =>
        `<b>Version ${r.version}: ${r.status}</b><br>${r.change_reason}, adjuster ${r.adjuster_id}` +
        `<br>Valid from ${dateLabel(r.valid_from, true)}${r.valid_to ? " to " + dateLabel(r.valid_to, true) : ", still current"}`);
    });
    /* months along the bottom */
    for (let m = new Date(Math.ceil(start) * 864e5); m.getTime() / 864e5 <= end; m.setUTCMonth(m.getUTCMonth() + 1)) {
      if (m.getUTCDate() !== 1) { m.setUTCDate(1); continue; }
      const xd = m.getTime() / 864e5;
      if (narrow && m.getUTCMonth() % 2) continue;
      text(f.g, f.x(xd), f.py[0] + 18, m.toLocaleDateString("en-GB", { month: "short", timeZone: "UTC" }), "tick small", "middle");
    }
    const steps = (key) => {
      const pts = [[f.x(start), f.y(0)]];
      balances.forEach((b) => { const x = f.x(day(b.d)); pts.push([x, pts[pts.length - 1][1]], [x, f.y(b[key])]); });
      pts.push([f.x(end), pts[pts.length - 1][1]]);
      return pts;
    };
    line(f.g, steps("reserve"), "s2");
    line(f.g, steps("paid"), "s1");
    /* the quarter ends: what the as-of join returns there */
    a.forEach((r) => {
      const x = f.x(day(r.valuation_date));
      text(f.g, x, bandY + bandH + 16, dateLabel(r.valuation_date), "ref-label", "middle");
      el("line", { x1: x, x2: x, y1: bandY + bandH + 22, y2: f.py[0], class: "asof-line" }, f.g);
      hoverTarget(f.g, { x: x - 8, y: bandY + bandH + 4, width: 16, height: f.py[0] - bandY - bandH - 4 }, () =>
        `<b>As of ${dateLabel(r.valuation_date, true)}</b><br>${r.status}, adjuster ${r.adjuster_id} (version ${r.version})` +
        `<br>Paid to date ${eur(r.paid_to_date)}<br>Case reserve ${eur(r.case_reserve)}`);
    });
    keyboard(f.svg);
    table(host, ["As of", "Status", "Adjuster", "Version", "Paid to date", "Case reserve", "Incurred"],
      a.map((r) => [r.valuation_date, r.status, r.adjuster_id, r.version, eur(r.paid_to_date), eur(r.case_reserve), eur(r.incurred)]),
      "what the as-of join returns at each quarter end, euros");
    table(host, ["Date", "Type", "Amount", "Adjuster"],
      t.map((r) => [r.transaction_date, r.transaction_type, eur(r.amount), r.adjuster_id]), "every transaction, euros");
  }

  /* Benford: observed share of each first digit (bars) against Benford's law (dots),
     one panel per sample, on one shared scale. */
  function benford(host) {
    const B = D.benford, samples = D.benfordSamples;
    const ymax = Math.max(...samples.flatMap((s) => B[s.key].digits.map((d) => Math.max(d.observed_share, d.benford_share)))) * 1.1;
    legend(host, [["s1", "Observed share", "box"], ["ink", "Benford's law", "dot"]]);
    const wrap = document.createElement("div"); wrap.className = "multiples two"; host.appendChild(wrap);
    samples.forEach((s) => {
      const rows = B[s.key].digits;
      const cell = document.createElement("div"); wrap.appendChild(cell);
      const pt = document.createElement("p"); pt.className = "panel-title"; pt.textContent = s.label; cell.appendChild(pt);
      const f = frame(cell, { width: 420, height: 250, minH: 210, fixedH: true, x: [0.5, 9.5], y: [0, ymax],
        xticks: rows.map((r) => [r.digit, String(r.digit)]), yfmt: (y) => pct(y), margin: { l: 44, b: 40, r: 8 },
        xlabel: "First digit", aria: `First digits of ${s.label.toLowerCase()} against Benford's law` });
      const bw = (f.x(1) - f.x(0)) - 2;
      rows.forEach((r) => {
        const x0 = f.x(r.digit) - bw / 2, y0 = f.y(r.observed_share);
        if (r.observed > 0) el("path", { d: roundedTop(x0, y0, bw, f.py[0] - y0, 4), class: "bar s1" }, f.g);
        dot(f.g, f.x(r.digit), f.y(r.benford_share), "ink", 4);
        hoverTarget(f.g, { x: x0, y: f.py[1], width: bw, height: f.py[0] - f.py[1] }, () =>
          `<b>First digit ${r.digit}</b><br>${thou(r.observed)} amounts, ${pct(r.observed_share, 1)}` +
          `<br>Benford's law: ${pct(r.benford_share, 1)} (${thou(r.expected)} expected)`);
      });
      keyboard(f.svg);
    });
    table(host, ["Sample", "Digit", "Amounts", "Observed share", "Benford share", "Expected"],
      samples.flatMap((s) => B[s.key].digits.map((r) => [s.short, r.digit, thou(r.observed), pct(r.observed_share, 1),
        pct(r.benford_share, 1), thou(r.expected)])));
  }

  /* Adjusters: each one's median payment as a robust z-score. The usual flag is 3.5. */
  function adjusters(host) {
    const rows = D.adjusters, flag = 3.5;
    const lim = Math.max(flag + 0.5, ...rows.map((r) => Math.abs(r.robust_z) + 0.3));
    const W = Math.max(280, Math.round(host.getBoundingClientRect().width) || 720);
    const narrow = W < 480, labelW = narrow ? 92 : 168, rowH = 24, top = 8, H = top + rows.length * rowH + 40;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img",
      "aria-label": "Each adjuster's median payment as a robust z-score, with the flag at 3.5 either side" }, host);
    const x = linear(-lim, lim, labelW, W - 16), y0 = top + rows.length * rowH;
    [-3, -2, -1, 0, 1, 2, 3].filter((t) => Math.abs(t) <= lim).forEach((t) => {
      el("line", { x1: x(t), x2: x(t), y1: top, y2: y0, class: t === 0 ? "refline" : "grid" }, svg);
      text(svg, x(t), y0 + 16, t > 0 ? "+" + t : String(t).replace("-", "−"), "tick small", "middle");
    });
    [-flag, flag].forEach((t) => el("line", { x1: x(t), x2: x(t), y1: top - 4, y2: y0, class: "flagline" }, svg));
    text(svg, x(flag) - 6, top + 10, "flag at 3.5", "ref-label halo", "end");
    rows.forEach((r, i) => {
      const y = top + (i + 0.5) * rowH;
      text(svg, labelW - 10, y + 4, narrow ? r.adjuster_name.replace("Adjuster ", "Adj. ")
        : `${r.adjuster_name} · ${thou(r.payments)}`, "tick", "end");
      el("line", { x1: x(0), x2: x(r.robust_z), y1: y, y2: y, class: "connector" }, svg);
      dot(svg, x(r.robust_z), y, "s1", 4.5);
      hoverTarget(svg, { x: 0, y: y - rowH / 2, width: W, height: rowH }, () =>
        `<b>${r.adjuster_name}</b><br>${thou(r.payments)} payments, median ${eur(r.median_payment)}` +
        `<br>Robust z ${fmt(r.robust_z, 2)}`);
    });
    text(svg, W - 16, H - 2, "robust z-score of the median payment", "tick small", "end");
    keyboard(svg, { down: 1 });
    table(host, ["Adjuster", "Payments", "Median payment", "Robust z"],
      rows.map((r) => [r.adjuster_name, thou(r.payments), eur(r.median_payment), fmt(r.robust_z, 3)]),
      `median of medians ${eur(rows[0].median_of_medians)}, MAD ${eur(rows[0].mad)}`);
  }

  function signedPct(v) {
    return ((v >= 0 ? "+" : "−") + Math.abs(100 * v).toFixed(1) + "%");
  }

  const charts = { funnel, triangle, intervals, pit, coverage, methods, relativities, credibility, lorenz,
    asof, timeline, benford, adjusters };
  const hosts = [...document.querySelectorAll("[data-chart]")];
  const widths = new Map();
  function render(host) { host.innerHTML = ""; widths.set(host, host.clientWidth); charts[host.dataset.chart](host); }
  hosts.forEach(render);
  let pending;
  window.addEventListener("resize", () => { clearTimeout(pending); pending = setTimeout(() => hosts.forEach((h) => {
    if (Math.abs(h.clientWidth - widths.get(h)) > 24) render(h); }), 150); });

  /* section nav: mark the section being read */
  const links = [...document.querySelectorAll(".toc a[href^='#']")];
  const sections = links.map((a) => document.getElementById(a.getAttribute("href").slice(1))).filter(Boolean);
  if (sections.length) {
    /* the current section is the last whose heading has passed the top third of the viewport */
    let ticking = false;
    function markCurrent() {
      ticking = false;
      let cur = null;
      for (const s of sections) if (s.getBoundingClientRect().top < window.innerHeight / 3) cur = s.id;
      links.forEach((a) => { if (a.getAttribute("href") === "#" + cur) a.setAttribute("aria-current", "true");
        else a.removeAttribute("aria-current"); });
    }
    window.addEventListener("scroll", () => { if (!ticking) { ticking = true; requestAnimationFrame(markCurrent); } },
      { passive: true });
    markCurrent();
  }

  /* the page's own tables keep their stop without this script; with it, only where they scroll */
  document.querySelectorAll(".table-scroll[tabindex]").forEach((box) => tabStop(box));

  /* a scroll hint above a wide table, shown only while the table overflows its box */
  document.querySelectorAll(".scroll-hint").forEach((hint) => {
    const box = hint.nextElementSibling;
    const fit = () => { hint.hidden = box.scrollWidth <= box.clientWidth + 1; };
    fit();
    window.addEventListener("resize", fit, { passive: true });
  });

  /* ui.js draws a second, larger copy of a chart in the enlarged view */
  window.LedgerCharts = { draw: (name, host) => charts[name](host), tip, hideTip, tabStop };
})();
