/* Loss Ledger motion: the few moves the controls share. Each answers something the reader
   did, and each is skipped under reduced motion or forced colours, when the end state is
   simply shown. Durations and easing match the portfolio's (--motion-* in style.css).
     morph(el, text)          one label turns into the next, letter by letter
     arc(el, dx, dy, opts)    an element travels a curve between an offset and its seat
     genie(el, target, opts)  a sheet is drawn into, or poured out of, a small button */
window.LedgerMotion = (function () {
  "use strict";
  const query = matchMedia("(prefers-reduced-motion: reduce), (forced-colors: active)");
  const still = () => query.matches || !Element.prototype.animate;
  const EASE = "cubic-bezier(.2, .7, .2, 1)";
  const clamp = (v) => Math.max(0, Math.min(1, v));
  const mix = (a, b, t) => a + (b - a) * t;
  const smooth = (t) => t * t * (3 - 2 * t);

  /* ---------- text morph ---------- */
  /* Which letters stay: in a short label the longest common subsequence, in a long one only
     the shared start and end, so letters never fly across a sentence. Returns new -> old. */
  function kept(a, b) {
    const map = new Map();
    let i = 0, j = 0;
    while (i < a.length && i < b.length && a[i] === b[i]) { map.set(i, i); i++; }
    while (j < a.length - i && j < b.length - i && a[a.length - 1 - j] === b[b.length - 1 - j]) {
      map.set(b.length - 1 - j, a.length - 1 - j); j++;
    }
    const m = a.length - i - j, n = b.length - i - j;
    if (Math.max(a.length, b.length) > 24 || !m || !n) return map;
    const L = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
    for (let x = m - 1; x >= 0; x--) for (let y = n - 1; y >= 0; y--)
      L[x][y] = a[i + x] === b[i + y] ? L[x + 1][y + 1] + 1 : Math.max(L[x + 1][y], L[x][y + 1]);
    for (let x = 0, y = 0; x < m && y < n;) {
      if (a[i + x] === b[i + y]) map.set(i + y++, i + x++);
      else if (L[x + 1][y] >= L[x][y + 1]) x++; else y++;
    }
    return map;
  }
  function boxes(el) {
    const node = el.firstChild, range = document.createRange(), out = [];
    if (!node || node.nodeType !== 3) return out;
    for (let i = 0; i < node.length; i++) {
      range.setStart(node, i); range.setEnd(node, i + 1);
      out.push(range.getBoundingClientRect());
    }
    return out;
  }
  const morphing = new WeakMap();
  /* The element holds its new text from the first frame, so screen readers, selection and
     tests never see a half-morphed word; the letters that move are a hidden overlay. */
  function morph(el, to, from) {
    if (morphing.has(el)) morphing.get(el)();
    if (from === undefined) from = el.textContent;
    if (from === to || still() || from.length > 120 || to.length > 120 || !el.getClientRects().length) {
      el.textContent = to;
      return;
    }
    el.textContent = from;
    const before = boxes(el), w0 = el.getBoundingClientRect().width;
    el.textContent = to;
    const after = boxes(el), w1 = el.getBoundingClientRect().width;
    const host = el.offsetParent || document.body, frame = host.getBoundingClientRect();
    const ox = frame.left + host.clientLeft - host.scrollLeft, oy = frame.top + host.clientTop - host.scrollTop;
    const cs = getComputedStyle(el), layer = document.createElement("span");
    layer.className = "morph";
    layer.setAttribute("aria-hidden", "true");
    // one by one: the browser reports no `font` shorthand once a property outside it is set
    for (const p of ["fontFamily", "fontSize", "fontWeight", "fontStyle", "fontKerning", "fontVariantNumeric",
      "fontOpticalSizing", "letterSpacing", "color"]) layer.style[p] = cs[p];
    const moves = [], map = kept(from, to), used = new Set(map.values());
    const letter = (ch, r, frames, options) => {
      if (!ch.trim() || !r) return;
      const s = document.createElement("span");
      s.textContent = ch;
      s.style.cssText = `left:${r.left - ox}px;top:${r.top - oy}px;line-height:${r.height}px`;
      layer.appendChild(s);
      moves.push([s, frames, options]);
    };
    [...from].forEach((ch, i) => { if (!used.has(i)) letter(ch, before[i],
      [{ opacity: 1 }, { opacity: 0, transform: "translateY(-.32em) scale(.9)", filter: "blur(2px)" }],
      { duration: 170, easing: "ease-in" }); });
    [...to].forEach((ch, i) => {
      if (map.has(i)) {
        const a = before[map.get(i)], b = after[i];
        if (a && b) letter(ch, b, [{ transform: `translate(${a.left - b.left}px, ${a.top - b.top}px)` }, { transform: "none" }],
          { duration: 320, easing: EASE });
      } else letter(ch, after[i],
        [{ opacity: 0, transform: "translateY(.36em) scale(.9)", filter: "blur(2px)" }, { opacity: 1, transform: "none", filter: "blur(0)" }],
        { duration: 260, delay: 60 + Math.min(i, 20) * 9, easing: EASE });
    });
    host.appendChild(layer);
    el.classList.add("is-morphing");
    const running = moves.map(([s, f, o]) => s.animate(f, { fill: "both", ...o }));
    if (cs.display !== "block" && w0 !== w1)
      running.push(el.animate([{ width: w0 + "px" }, { width: w1 + "px" }], { duration: 320, easing: EASE }));
    let over = false;
    const end = () => {
      if (over) return;
      over = true;
      running.forEach((a) => a.cancel());
      layer.remove();
      el.classList.remove("is-morphing");
      morphing.delete(el);
    };
    morphing.set(el, end);
    Promise.all(running.map((a) => a.finished)).then(end, end);
    setTimeout(end, 700);   // a browser may stall animations; the label must show regardless
  }

  /* ---------- arc ---------- */
  /* a quadratic curve from (dx, dy) to the element's own place, bowed sideways by `bend` */
  function arc(el, dx, dy, { bend = 0.35, back = false, duration = 360, delay = 0 } = {}) {
    if (still()) return null;
    const cx = dx / 2 + dy * bend, cy = dy / 2 - dx * bend, frames = [];
    for (let k = 0; k <= 12; k++) {
      const t = k / 12, u = 1 - t;
      frames.push({ transform: `translate(${u * u * dx + 2 * u * t * cx}px, ${u * u * dy + 2 * u * t * cy}px) scale(${mix(0.4, 1, t)})`,
        opacity: clamp(t * 2.4) });
    }
    return el.animate(back ? frames.reverse() : frames,
      { duration, delay, easing: back ? "cubic-bezier(.5, 0, .8, .4)" : "cubic-bezier(.2, .9, .25, 1.06)", fill: "both" });
  }

  /* ---------- genie ---------- */
  /* The sheet is cut into bands. Each frame places every band's top and bottom edge on the
     curve between the sheet and the button, and a projective transform fits the band between
     them, so the outline stays smooth with few bands. The rows nearest the button go first;
     where the button lies behind the sheet, the shorter side goes in as one piece. */
  function genie(el, target, { back = false, layer = document.body, duration = 480 } = {}) {
    if (still()) return Promise.resolve();
    const r = el.getBoundingClientRect(), t = target.getBoundingClientRect();
    if (!r.width || !r.height) return Promise.resolve();
    const tx = t.left + t.width / 2, ty = t.top + t.height / 2, tw = Math.max(4, t.width * 0.7);
    const source = el.cloneNode(true);
    source.querySelectorAll(".hit, .sr-only, details > :not(summary)").forEach((n) => n.remove());
    source.removeAttribute("id");
    source.style.cssText = `position:absolute;left:0;margin:0;width:${r.width}px;height:${r.height}px;max-width:none;max-height:none;visibility:visible`;
    const nodes = source.querySelectorAll("*").length;
    const N = Math.max(6, Math.min(16, Math.floor(6000 / nodes))), h = r.height / N;
    const ghost = document.createElement("div");
    ghost.className = "genie";
    ghost.setAttribute("aria-hidden", "true");
    ghost.inert = true;
    const bands = Array.from({ length: N }, (_, i) => {
      const band = document.createElement("div"), copy = i ? source.cloneNode(true) : source;
      band.style.cssText = `width:${r.width}px;height:${h + (i < N - 1 ? 1 : 0)}px`;
      copy.style.top = -i * h + "px";
      band.appendChild(copy);
      ghost.appendChild(band);
      return band;
    });
    layer.appendChild(ghost);
    bands.forEach((b) => { b.firstChild.scrollTop = el.scrollTop; });
    el.style.visibility = "hidden";
    const down = r.bottom - ty > ty - r.top, reach = Math.max(1, down ? r.bottom - ty : ty - r.top);
    const edge = (v, p) => {
      const y0 = r.top + v * r.height, far = Math.max(0, down ? y0 - ty : ty - y0) / reach;
      const qx = smooth(clamp((p - far * 0.34) / 0.56)), qy = Math.pow(clamp((p - 0.12 - far * 0.2) / 0.68), 1.8);
      const w = mix(r.width, tw, qx);
      return { x: mix(r.left + r.width / 2, tx, qx) - w / 2, y: mix(y0, ty, qy), w };
    };
    const place = (p) => {
      ghost.style.opacity = 1 - clamp((p - 0.88) / 0.12);
      let a = edge(0, p);
      for (let i = 0; i < N; i++) {
        const b = edge((i + 1) / N, p), k = a.w / b.w, g = (k - 1) / h;
        bands[i].style.transform = `matrix3d(${a.w / r.width},0,0,0, ${(b.x * k - a.x) / h},${(b.y * k - a.y) / h},0,${g}, 0,0,1,0, ${a.x},${a.y},0,1)`;
        a = b;
      }
    };
    return new Promise((resolve) => {
      let t0 = null, painted = false;   // the clock starts once the bands have been painted
      const finish = () => { ghost.remove(); el.style.visibility = ""; resolve(); };
      const step = (now) => {
        if (!ghost.isConnected) return finish();
        if (!painted) { painted = true; return requestAnimationFrame(step); }
        if (t0 === null) t0 = now;
        const p = clamp((now - t0) / duration);
        place(back ? p : 1 - p);
        if (p < 1) requestAnimationFrame(step); else finish();
      };
      place(back ? 0 : 1);
      requestAnimationFrame(step);
    });
  }

  return { still, morph, arc, genie };
})();
