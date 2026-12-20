/* Loss Ledger report charts: vanilla SVG, theme tokens from CSS custom properties.
   Helpers (frame, scales, tooltip, table view, nav, theme toggle) are shared with the
   Telematics Risk Model report. Every chart has a hover layer and a table view. */
(function () {
  "use strict";
  const D = window.CASE_DATA;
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
  function showTip(evt, html) {
    tip.innerHTML = html;
    tip.style.display = "block";
    const r = tip.getBoundingClientRect();
    let x = evt.clientX + 14, y = evt.clientY + 14;
    if (x + r.width > window.innerWidth - 8) x = Math.max(8, evt.clientX - r.width - 14);
    if (y + r.height > window.innerHeight - 8) y = evt.clientY - r.height - 14;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }
  function hideTip() { tip.style.display = "none"; }
  function hoverTarget(parent, attrs, html) {
    const t = el(attrs.tag || "rect", Object.assign({ class: "hit", tabindex: 0 }, attrs), parent);
    t.removeAttribute("tag");
    t.addEventListener("mousemove", (e) => showTip(e, html()));
    t.addEventListener("mouseleave", hideTip);
    t.addEventListener("focus", () => { const b = t.getBoundingClientRect();
      showTip({ clientX: b.right, clientY: b.top }, html()); });
    t.addEventListener("blur", hideTip);
    return t;
  }

  /* ---------- table view ---------- */
  function table(host, head, rows, caption) {
    const det = document.createElement("details");
    det.className = "table-view";
    det.innerHTML = `<summary>Table view${caption ? ": " + caption : ""}</summary>`;
    const tbl = document.createElement("table");
    tbl.innerHTML = "<thead><tr>" + head.map((h) => `<th>${h}</th>`).join("") + "</tr></thead><tbody>" +
      rows.map((r) => "<tr>" + r.map((c) => `<td>${c}</td>`).join("") + "</tr>").join("") + "</tbody>";
    /* the box that scrolls is a labelled, focusable region, so keyboards can scroll it too */
    const box = document.createElement("div");
    box.className = "table-scroll";
    box.tabIndex = 0;
    box.setAttribute("role", "region");
    const title = host.closest("figure")?.querySelector("figcaption b")?.textContent;
    box.setAttribute("aria-label", [title || "Chart", caption || "data table"].join(": "));
    box.appendChild(tbl);
    det.appendChild(box);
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
    /* nearest-x crosshair over the whole plot area. It is also a keyboard slider: arrow keys
       step one point, Page Up and Page Down ten, Home and End jump to the ends, and screen
       readers hear the same text as the tooltip. */
    const v = el("line", { y1: f.py[1], y2: f.py[0], class: "crosshair" }, f.g);
    v.style.display = "none";
    const r = el("rect", { x: f.px[0], y: f.py[1], width: f.px[1] - f.px[0], height: f.py[0] - f.py[1], class: "hit",
      tabindex: 0, role: "slider", "aria-label": label, "aria-valuemin": 1, "aria-valuemax": xs.length }, f.svg);
    let cur = 0;
    const plain = (html) => html.replace(/<br>/g, ". ").replace(/<[^>]+>/g, "");
    function place(i) {
      cur = i;
      v.setAttribute("x1", f.x(xs[i])); v.setAttribute("x2", f.x(xs[i])); v.style.display = "";
      r.setAttribute("aria-valuenow", i + 1);
      r.setAttribute("aria-valuetext", plain(fn(i)));
    }
    function atPoint(i) {
      const pt = f.svg.createSVGPoint(); pt.x = f.x(xs[i]); pt.y = f.py[1];
      const s = pt.matrixTransform(f.svg.getScreenCTM());
      return { clientX: s.x, clientY: s.y };
    }
    r.addEventListener("mousemove", (e) => {
      const pt = f.svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
      const loc = pt.matrixTransform(f.svg.getScreenCTM().inverse());
      let best = 0;
      xs.forEach((xv, i) => { if (Math.abs(f.x(xv) - loc.x) < Math.abs(f.x(xs[best]) - loc.x)) best = i; });
      place(best);
      showTip(e, fn(best));
    });
    r.addEventListener("mouseleave", () => { v.style.display = "none"; hideTip(); });
    r.addEventListener("focus", () => { place(cur); showTip(atPoint(cur), fn(cur)); });
    r.addEventListener("blur", () => { v.style.display = "none"; hideTip(); });
    r.addEventListener("keydown", (e) => {
      const last = xs.length - 1;
      const step = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, PageUp: 10, PageDown: -10 }[e.key];
      let i;
      if (step !== undefined) i = Math.max(0, Math.min(last, cur + step));
      else if (e.key === "Home") i = 0;
      else if (e.key === "End") i = last;
      else return;
      e.preventDefault();
      place(i);
      showTip(atPoint(i), fn(i));
    });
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
      area.innerHTML = ""; verdict.innerHTML = ""; tableHost.innerHTML = "";
      const W = Math.max(280, Math.round(area.getBoundingClientRect().width) || 720);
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

      const inside = b.actual_reserve >= b.reserve_p02_5 && b.actual_reserve <= b.reserve_p97_5;
      const where = inside ? "Inside" : (b.actual_reserve < b.reserve_p02_5 ? "Below" : "Above");
      stat(verdict, thou(b.estimated_reserve), `Estimated reserve, ${VY} ($000)`);
      stat(verdict, `${thou(b.reserve_p02_5)}–${thou(b.reserve_p97_5)}`, "95% interval (Mack, lognormal)");
      stat(verdict, thou(b.actual_reserve), "Actually paid afterwards ($000)");
      stat(verdict, `${where} the interval`, `PIT ${b.pit.toFixed(2)}, coefficient of variation ${(100 * b.mack_cv).toFixed(1)}%`,
        inside ? "hit-ok" : "miss");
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

  function signedPct(v) {
    return ((v >= 0 ? "+" : "−") + Math.abs(100 * v).toFixed(1) + "%");
  }

  const charts = { funnel, triangle, intervals, pit, coverage, methods, relativities, credibility, lorenz };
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

  /* a scroll hint above a wide table, shown only while the table overflows its box */
  document.querySelectorAll(".scroll-hint").forEach((hint) => {
    const box = hint.nextElementSibling;
    const fit = () => { hint.hidden = box.scrollWidth <= box.clientWidth + 1; };
    fit();
    window.addEventListener("resize", fit, { passive: true });
  });

  /* theme toggle: stamps data-theme on <html>, remembered per viewer (applied early in <head>) */
  const btn = document.getElementById("theme-toggle");
  const root = document.documentElement;
  if (!btn) return; /* embedded copies let the host set the theme */
  function current() { return root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"); }
  function sync() { btn.textContent = current() === "dark" ? "Light mode" : "Dark mode"; }
  btn.addEventListener("click", () => { root.dataset.theme = current() === "dark" ? "light" : "dark";
    try { localStorage.setItem("theme", root.dataset.theme); } catch (e) { /* ignore */ } sync(); });
  sync();
})();
