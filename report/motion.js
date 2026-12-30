/* Loss Ledger motion: the few moves the controls share. Each answers something the reader
   did, and each is skipped under reduced motion or forced colours, when the end state is
   simply shown. Durations and easing match the portfolio's (--motion-* in style.css).
     morph(el, text)          one label turns into the next, letter by letter
     arc(el, dx, dy, opts)    an element travels a curve between an offset and its seat
     genie(el, target, opts)  a sheet leans in from its button, or back towards it
   Keep them small: motion here is feedback, and should not be what the reader looks at. */
window.LedgerMotion = (function () {
  "use strict";
  const query = matchMedia("(prefers-reduced-motion: reduce), (forced-colors: active)");
  const still = () => query.matches || !Element.prototype.animate;
  const EASE = "cubic-bezier(.2, .7, .2, 1)";
  const clamp = (v) => Math.max(0, Math.min(1, v));
  const mix = (a, b, t) => a + (b - a) * t;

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
      [{ opacity: 1 }, { opacity: 0, transform: "translateY(-.18em)" }],
      { duration: 170, easing: "ease-in" }); });
    [...to].forEach((ch, i) => {
      if (map.has(i)) {
        const a = before[map.get(i)], b = after[i];
        if (a && b) letter(ch, b, [{ transform: `translate(${a.left - b.left}px, ${a.top - b.top}px)` }, { transform: "none" }],
          { duration: 320, easing: EASE });
      } else letter(ch, after[i],
        [{ opacity: 0, transform: "translateY(.18em)" }, { opacity: 1, transform: "none" }],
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
      layer.remove();   // first, so that nothing after it can leave the letters on the page
      running.forEach((a) => a.cancel());
      el.classList.remove("is-morphing");
      morphing.delete(el);
    };
    morphing.set(el, end);
    Promise.all(running.map((a) => a.finished)).then(end, end);
    setTimeout(end, 700);   // a browser may stall animations; the label must show regardless
  }

  /* ---------- arc ---------- */
  /* a quadratic curve from (dx, dy) to the element's own place, bowed sideways by `bend` */
  function arc(el, dx, dy, { bend = 0.2, back = false, duration = 360, delay = 0 } = {}) {
    if (still()) return null;
    const cx = dx / 2 + dy * bend, cy = dy / 2 - dx * bend, frames = [];
    for (let k = 0; k <= 12; k++) {
      const t = k / 12, u = 1 - t;
      frames.push({ transform: `translate(${u * u * dx + 2 * u * t * cx}px, ${u * u * dy + 2 * u * t * cy}px) scale(${mix(0.92, 1, t)})`,
        opacity: clamp(t * 2.4) });
    }
    return el.animate(back ? frames.reverse() : frames,
      { duration, delay, easing: back ? "cubic-bezier(.5, 0, .8, .4)" : EASE, fill: "both" });
  }

  /* ---------- genie ---------- */
  /* A hint of one: the sheet fades in from a slight tilt, its edge nearest the button narrowed
     towards it, and leaves the same way. It never becomes a funnel, so its text stays legible. */
  async function genie(el, target, { back = false, duration = 240 } = {}) {
    if (still()) return;
    const r = el.getBoundingClientRect(), t = target.getBoundingClientRect();
    const x = clamp((t.left + t.width / 2 - r.left) / r.width), y = clamp((t.top + t.height / 2 - r.top) / r.height);
    const away = { opacity: 0, transform: `perspective(1200px) rotateX(${y < 0.5 ? 6 : -6}deg) scale(.96)` };
    const here = { opacity: 1, transform: "perspective(1200px) rotateX(0deg) scale(1)" };
    el.style.transformOrigin = `${100 * x}% ${100 * y}%`;
    const move = el.animate(back ? [here, away] : [away, here], { duration, easing: back ? "ease-in" : EASE, fill: "both" });
    const over = new Promise((resolve) => setTimeout(resolve, duration + 300));   // open or close even if the browser stalls it
    await Promise.race([move.finished.catch(() => {}), over]);
    move.cancel();
  }

  return { still, morph, arc, genie };
})();
