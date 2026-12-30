/* Loss Ledger controls: search, theme, the quick menu, enlarged charts, copy buttons and the
   section marker. The markup is in bar-tools.html and quick_menu() in build_report.py; the
   moves are in motion.js. Everything works by keyboard and without motion. */
(function () {
  "use strict";
  const M = window.LedgerMotion, root = document.documentElement;
  const $ = (id) => document.getElementById(id);
  const make = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  };
  const icon = (paths, cls) => `<svg class="icon ${cls || ""}" viewBox="0 0 24 24" aria-hidden="true">${paths}</svg>`;

  /* ---------- theme: the sun sets as the moon rises, and the ink cross-fades ---------- */
  const toggle = $("theme-toggle");
  if (toggle) {
    const current = () => root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const sync = () => {
      const dark = current() === "dark";
      toggle.dataset.mode = dark ? "dark" : "light";
      toggle.setAttribute("aria-label", dark ? "Switch to light theme" : "Switch to dark theme");
    };
    let fading;
    toggle.addEventListener("click", () => {
      const next = current() === "dark" ? "light" : "dark";
      root.classList.add("theme-switching");
      clearTimeout(fading);
      fading = setTimeout(() => root.classList.remove("theme-switching"), 340);
      root.dataset.theme = next;
      try { localStorage.setItem("theme", next); } catch (e) { /* storage blocked */ }
      sync();
    });
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", sync);
    sync();
  }

  /* ---------- edge light: it follows a mouse along the border of a sheet ---------- */
  if (matchMedia("(hover: hover) and (pointer: fine)").matches && !M.still()) {
    let queued = null;
    document.addEventListener("pointermove", (e) => {
      const first = !queued;
      queued = e;
      if (first) requestAnimationFrame(() => {
        const at = queued, sheet = at.target.closest && at.target.closest(".statement, figure, .sheet");
        queued = null;
        if (!sheet) return;
        const r = sheet.getBoundingClientRect();
        sheet.style.setProperty("--gx", at.clientX - r.left + "px");
        sheet.style.setProperty("--gy", at.clientY - r.top + "px");
      });
    }, { passive: true });
  }

  /* ---------- section marker: one rule slides between the section links ---------- */
  const toc = document.querySelector(".toc");
  if (toc) {
    const ink = make("i", "toc-ink");
    ink.setAttribute("aria-hidden", "true");
    toc.appendChild(ink);
    let last = null;
    const place = () => {
      const a = toc.querySelector('a[aria-current="true"]');
      ink.classList.toggle("is-on", !!a);
      if (!a) { last = null; return; }
      const left = a.offsetLeft;
      // the leading edge moves first and the trailing edge catches up, so the rule stretches
      ink.dataset.to = last === null ? "none" : left > last ? "right" : "left";
      ink.style.left = left + "px";
      ink.style.right = toc.clientWidth - left - a.offsetWidth + "px";
      if (left !== last && (left < toc.scrollLeft + 24 || left + a.offsetWidth > toc.scrollLeft + toc.clientWidth - 24))
        toc.scrollTo({ left: left - toc.clientWidth / 2 + a.offsetWidth / 2, behavior: M.still() ? "auto" : "smooth" });
      last = left;
    };
    toc.classList.add("has-ink");
    new MutationObserver(place).observe(toc, { subtree: true, attributes: true, attributeFilter: ["aria-current"] });
    addEventListener("resize", place, { passive: true });
    if (document.fonts) document.fonts.ready.then(place);
    place();
  }

  /* ---------- page tabs: on a narrow screen, a strip that starts at the open page ---------- */
  const tabs = document.querySelector(".cases");
  if (tabs) {
    const more = () => {
      tabs.classList.toggle("more-before", tabs.scrollLeft > 1);
      tabs.classList.toggle("more-after", tabs.scrollLeft + tabs.clientWidth < tabs.scrollWidth - 1);
    };
    const settle = () => {
      const a = tabs.querySelector(":focus-visible") || tabs.querySelector("[aria-current]");   // a resize keeps the tab in use
      if (a) tabs.scrollLeft = a.offsetLeft - tabs.offsetLeft - (tabs.clientWidth - a.offsetWidth) / 2;   // at once: nothing moves on arrival
      more();
    };
    tabs.addEventListener("scroll", more, { passive: true });
    // a browser may leave a half-hidden tab where it is when the keyboard reaches it; a click must not move it
    tabs.addEventListener("focusin", (e) => {
      if (e.target.matches(":focus-visible")) e.target.scrollIntoView({ block: "nearest", inline: "nearest" });
    });
    new ResizeObserver(settle).observe(tabs);
    if (document.fonts) document.fonts.ready.then(settle);
  }

  /* ---------- search ---------- */
  const finder = $("finder"), input = $("finder-input"), form = $("finder-form"), opener = $("finder-open");
  const panel = $("finder-panel"), list = $("finder-list"), note = $("finder-note"), bar = document.querySelector("header.bar");
  const here = location.pathname.split("/").pop() || "index.html";
  let loading = null, picked = -1, returnTo = null;

  // a script rather than a fetch, so search also works on a page opened from a cloned folder
  function load() {
    if (!loading) loading = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = "search-index.js";
      s.onerror = () => { s.remove(); loading = null; reject(new Error("no index")); };   // the next key tries again
      s.onload = () => (window.LEDGER_INDEX ? resolve(window.LEDGER_INDEX) : s.onerror());
      document.head.appendChild(s);
    });
    return loading;
  }
  const fold = (s) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[–—‑]/g, "-").replace(/[’]/g, "'");
  const escapeRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

  function score(entry, words, whole) {
    // the address counts too: a query's file name says "gini" where its title asks a question
    const title = fold(entry.title), text = fold([entry.text, entry.page, entry.kind, entry.url.replace(/[-_#.]/g, " ")].join(" "));
    let total = title === whole ? 40 : title.startsWith(whole) ? 20 : 0;
    for (const w of words) {
      const starts = new RegExp("(^|[^a-z0-9])" + escapeRe(w));
      if (starts.test(title)) total += 10;
      else if (title.includes(w)) total += 5;
      else if (starts.test(text)) total += 2;
      else if (w.length > 2 && text.includes(w)) total += 1;
      else return 0;
    }
    return total + (entry.url.split("#")[0] === here ? 0.5 : 0);
  }
  function marked(parent, text, words) {
    const re = words.length ? new RegExp("(" + words.map(escapeRe).join("|") + ")", "ig") : null;
    (re ? text.split(re) : [text]).forEach((part, i) => {
      if (part) parent.appendChild(i % 2 ? make("mark", "", part) : document.createTextNode(part));
    });
  }
  function pick(i) {
    const options = [...list.children];
    if (options[picked]) options[picked].setAttribute("aria-selected", "false");
    picked = options.length ? (i + options.length) % options.length : -1;
    if (picked < 0) { input.removeAttribute("aria-activedescendant"); return; }
    options[picked].setAttribute("aria-selected", "true");
    options[picked].scrollIntoView({ block: "nearest" });
    input.setAttribute("aria-activedescendant", options[picked].id);
  }
  async function search() {
    const typed = input.value.trim();
    let index;
    try { index = await load(); } catch (e) {
      list.textContent = "";
      note.textContent = "The search index did not load. Check your connection and type again.";
      return;
    }
    if (typed !== input.value.trim() || !finder.classList.contains("is-open")) return;   // the reader typed on
    const words = fold(typed).split(/\s+/).filter(Boolean);
    const found = words.length
      ? index.map((e, i) => [score(e, words, fold(typed)), i]).filter(([s]) => s > 0)
        .sort((a, b) => b[0] - a[0] || a[1] - b[1]).map(([, i]) => index[i])
      : index.filter((e) => e.kind === "Page");
    const shown = found.slice(0, 8), before = list.children.length;
    list.textContent = "";
    shown.forEach((e, i) => {
      const a = make("a", "hit-row");
      a.href = e.url;
      a.id = "finder-" + i;
      a.tabIndex = -1;
      a.setAttribute("role", "option");
      a.setAttribute("aria-selected", "false");
      // rows already on screen stay put while the reader types; only new ones arrive
      if (i >= before) { a.classList.add("is-new"); a.style.setProperty("--i", i - before); }
      const title = make("b"), where = make("span", "hit-where", e.kind === "Page" ? "Page" : `${e.kind}, ${e.page}`), text = make("span", "hit-text");
      marked(title, e.title, words);
      marked(text, e.text, words);
      a.append(title, " ", where, " ", text);
      list.appendChild(a);
    });
    input.setAttribute("aria-expanded", String(shown.length > 0));
    note.textContent = !words.length ? "Go to a page, or type to search all five."
      : !found.length ? `Nothing matches “${typed}”. Try a method, a chart or a term, such as “interval”.`
      : found.length > shown.length ? `The first ${shown.length} of ${found.length} results`
      : `${found.length} ${found.length === 1 ? "result" : "results"}`;
    picked = -1;
    if (words.length) pick(0); else input.removeAttribute("aria-activedescendant");
  }
  function openFinder(from) {
    if (finder.classList.contains("is-open")) { input.focus(); return; }
    returnTo = from || opener;
    bar.classList.add("is-finding");
    const slot = finder.getBoundingClientRect(), inner = bar.querySelector(".bar-in"), pad = parseFloat(getComputedStyle(inner).paddingLeft);
    const start = matchMedia("(max-width: 860px)").matches ? inner.getBoundingClientRect().left + pad
      : bar.querySelector(".brand").getBoundingClientRect().right + 20;
    finder.style.setProperty("--open-w", Math.min(600, slot.right - start) + "px");
    finder.classList.add("is-open");
    opener.setAttribute("aria-expanded", "true");
    form.inert = false;
    if (toc && getComputedStyle(toc).order === "0") toc.inert = true;   // the bar covers it
    panel.hidden = false;
    input.focus({ preventScroll: true });
    search();
  }
  function closeFinder(refocus) {
    if (!finder.classList.contains("is-open")) return;
    finder.classList.remove("is-open");
    bar.classList.remove("is-finding");
    opener.setAttribute("aria-expanded", "false");
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    if (toc) toc.inert = false;
    form.inert = true;
    panel.hidden = true;
    input.value = "";
    list.textContent = "";
    if (refocus && returnTo) returnTo.focus({ preventScroll: true });
  }
  function arrive(url) {
    const hash = url.hash.slice(1);
    closeFinder(false);
    const goal = $(hash) || (hash ? $("console") : $("top"));   // a query's stem has no element: it opens in the console
    if (location.hash !== url.hash) location.hash = url.hash;
    if (!goal) return;
    const fold = goal.closest("details");
    if (fold) fold.open = true;
    goal.scrollIntoView({ block: "start" });
    if (!goal.hasAttribute("tabindex")) goal.tabIndex = -1;
    goal.focus({ preventScroll: true });
  }
  if (finder) {
    opener.addEventListener("click", () => openFinder(opener));
    for (const type of ["pointerenter", "focus"]) opener.addEventListener(type, () => load().catch(() => {}), { once: true });
    $("finder-close").addEventListener("click", () => closeFinder(true));
    input.addEventListener("input", search);
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") { e.preventDefault(); pick(picked + 1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); pick(picked < 0 ? -1 : picked - 1); }
    });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const a = list.children[picked];
      if (a) a.click();
    });
    list.addEventListener("click", (e) => {
      const a = e.target.closest("a");
      if (!a || e.metaKey || e.ctrlKey || e.shiftKey) return;
      const url = new URL(a.href);
      if ((url.pathname.split("/").pop() || "index.html") === here) { e.preventDefault(); arrive(url); }
    });
    finder.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); closeFinder(true); } });
    document.addEventListener("pointerdown", (e) => { if (!finder.contains(e.target)) closeFinder(false); });
    finder.addEventListener("focusout", (e) => { if (e.relatedTarget && !finder.contains(e.relatedTarget)) closeFinder(false); });
    addEventListener("resize", () => { if (innerWidth !== openFinder.width) closeFinder(false); openFinder.width = innerWidth; });
    openFinder.width = innerWidth;
    addEventListener("pageshow", (e) => { if (e.persisted) closeFinder(false); });
    document.addEventListener("keydown", (e) => {
      const slash = e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey;
      const k = e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey;
      if (!slash && !k) return;
      if (slash && e.target.closest("input, textarea, select, [contenteditable]")) return;
      if (document.querySelector("dialog[open]")) return;
      e.preventDefault();
      openFinder(document.activeElement !== document.body ? document.activeElement : opener);
    });
  }

  /* ---------- quick menu: appears once the header is behind the reader ---------- */
  const menu = $("quick"), menuBtn = $("quick-toggle"), items = $("quick-list");
  if (menu) {
    menu.hidden = false;
    const rows = [...items.children].reverse();   // the nearest to the button moves first
    let closing = null;
    const fly = (back) => {
      const b = menuBtn.getBoundingClientRect();
      return rows.map((li, i) => {
        const r = li.getBoundingClientRect();
        // a short way along the curve from the button, not the whole flight
        return M.arc(li, (b.left + b.width / 2 - (r.right - 24)) * 0.12, (b.top + b.height / 2 - (r.top + r.height / 2)) * 0.12,
          { back, duration: back ? 120 : 240, delay: back ? (rows.length - 1 - i) * 10 : i * 24 });
      }).filter(Boolean);
    };
    const setMenu = (open, refocus) => {
      if ((menuBtn.getAttribute("aria-expanded") === "true") === open) return;
      menuBtn.setAttribute("aria-expanded", String(open));
      menuBtn.setAttribute("aria-label", open ? "Close quick menu" : "Quick menu");
      rows.forEach((li) => li.getAnimations().forEach((a) => a.cancel()));
      if (open) {
        closing = null;
        items.hidden = false;
        items.scrollTop = items.scrollHeight;   // on a short screen the list scrolls: begin at the button's end
        fly(false).forEach((a) => a.finished.then(() => a.cancel(), () => {}));
      } else {
        const moves = closing = fly(true);
        items.inert = true;
        const over = new Promise((resolve) => setTimeout(resolve, 600));   // close even if the browser stalls the moves
        Promise.race([Promise.all(moves.map((a) => a.finished)), over]).then(() => {
          if (closing !== moves) return;
          items.hidden = true;
          items.inert = false;
          moves.forEach((a) => a.cancel());
        }, () => {});
      }
      if (open) items.inert = false;
      if (refocus) menuBtn.focus({ preventScroll: true });
    };
    const isOpen = () => menuBtn.getAttribute("aria-expanded") === "true";
    const show = () => {
      const on = scrollY > 420;
      if (on === menu.classList.contains("is-on")) return;
      if (!on) setMenu(false);
      menu.classList.toggle("is-on", on);
      menu.inert = !on;
    };
    menu.inert = true;
    addEventListener("scroll", show, { passive: true });
    show();
    menuBtn.addEventListener("click", () => setMenu(!isOpen()));
    menu.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && isOpen()) { setMenu(false, true); return; }
      if (!isOpen() || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
      e.preventDefault();
      const stops = [...items.querySelectorAll("a, button"), menuBtn], at = stops.indexOf(document.activeElement);
      stops[(at + (e.key === "ArrowUp" ? -1 : 1) + stops.length) % stops.length].focus();
    });
    menu.addEventListener("focusout", (e) => { if (e.relatedTarget && !menu.contains(e.relatedTarget)) setMenu(false); });
    document.addEventListener("pointerdown", (e) => { if (!menu.contains(e.target)) setMenu(false); });
    items.addEventListener("click", (e) => {
      const stop = e.target.closest("a, button");
      if (!stop) return;
      setMenu(false);
      if (stop.id === "quick-search") openFinder(menuBtn);
      if (stop.id === "quick-top") {
        e.preventDefault();
        scrollTo({ top: 0, behavior: M.still() ? "auto" : "smooth" });
        document.querySelector(".brand").focus({ preventScroll: true });
      }
    });
  }

  /* ---------- enlarge a chart: it leans in from its button, and back towards it ---------- */
  const GROW = '<path d="M14 10 20 4M15 4h5v5"/>', GROW2 = '<path d="M10 14 4 20M9 20H4v-5"/>';
  const drawings = window.LedgerCharts;
  if (drawings && typeof HTMLDialogElement === "function") {
    const box = make("dialog", "lightbox");
    box.innerHTML = `<figure class="lightbox-sheet"><button class="round lightbox-close" type="button" aria-label="Close the enlarged chart">${
      icon('<path d="M18 6 6 18"/><path d="m6 6 12 12"/>')}</button><figcaption></figcaption><div class="lightbox-pan" tabindex="0" role="region"><div class="lightbox-chart"></div></div></figure>`;
    document.body.appendChild(box);
    const sheet = box.firstElementChild, caption = box.querySelector("figcaption"), pan = box.querySelector(".lightbox-pan");
    const stage = box.querySelector(".lightbox-chart");
    let button = null, busy = false;
    const open = async (btn, figure, host) => {
      if (busy || box.open) return;
      busy = true;
      button = btn;
      caption.innerHTML = figure.querySelector("figcaption").innerHTML;
      const title = caption.querySelector("b");
      if (title) { title.id = "lightbox-title"; box.setAttribute("aria-labelledby", "lightbox-title"); pan.setAttribute("aria-labelledby", "lightbox-title"); }
      box.showModal();
      box.querySelector(".lightbox-close").focus({ preventScroll: true });   // left to itself, Chromium may choose the sheet, then drop it
      box.appendChild(drawings.tip);   // a dialog covers the page, so the tooltip comes with it
      // drawn at its full desktop size, then scaled up to the sheet; a phone pans across it
      stage.style.width = "760px";
      stage.innerHTML = "";
      for (const k in stage.dataset) delete stage.dataset[k];
      Object.assign(stage.dataset, host.dataset, { width: 760 });   // the same data, methods and all
      drawings.draw(host.dataset.chart, stage);
      const chosen = [...host.querySelectorAll(".controls button")].findIndex((b) => b.getAttribute("aria-pressed") === "true");
      if (chosen > 0) stage.querySelectorAll(".controls button")[chosen].click();   // and the same book
      stage.style.width = "";
      sheet.scrollTop = pan.scrollLeft = 0;
      box.classList.add("is-shown");
      await M.genie(sheet, btn);
      busy = false;
    };
    const close = async () => {
      if (busy || !box.open) return;
      busy = true;
      drawings.hideTip();
      box.classList.remove("is-shown");
      await M.genie(sheet, button, { back: true, duration: 180 });
      box.close();
    };
    box.addEventListener("close", () => {   // also reached when the browser closes it without asking
      busy = false;
      box.classList.remove("is-shown");
      drawings.hideTip();
      document.body.appendChild(drawings.tip);
      stage.innerHTML = "";
      if (button) button.focus({ preventScroll: true });
    });
    box.addEventListener("cancel", (e) => { e.preventDefault(); close(); });
    box.addEventListener("click", (e) => { if (e.target === box || e.target.closest(".lightbox-close")) close(); });
    document.querySelectorAll("main figure").forEach((figure) => {
      const host = figure.querySelector("[data-chart]"), title = figure.querySelector("figcaption b");
      if (!host || !title) return;
      const b = make("button", "round enlarge");
      b.type = "button";
      b.setAttribute("aria-label", `Enlarge chart: ${title.textContent}`);
      b.title = "Enlarge";
      b.innerHTML = icon(`<g class="ne">${GROW}</g><g class="sw">${GROW2}</g>`);
      b.addEventListener("click", () => open(b, figure, host));
      figure.classList.add("can-enlarge");
      figure.insertBefore(b, figure.querySelector("figcaption").nextSibling);
    });
  }

  /* ---------- copy a block of code ---------- */
  const said = make("p", "sr-only");
  said.setAttribute("role", "status");
  document.body.appendChild(said);
  document.querySelectorAll("pre.code, pre.repro").forEach((pre) => {
    const wrap = make("div", "code-box"), b = make("button", "copy"), label = make("span", "copy-label", "Copy");
    b.type = "button";
    b.innerHTML = `<span class="swap" aria-hidden="true">${
      icon('<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M4 16a2 2 0 0 1-1-1.7V5a2 2 0 0 1 2-2h9.3A2 2 0 0 1 16 4"/>', "swap-a")}${
      icon('<path class="tick-path" pathLength="1" d="m4 12.5 5 5L20 6.5"/>', "swap-b")}</span>`;
    b.appendChild(label);
    let timer;
    b.addEventListener("click", async () => {
      let done = "Copied";
      try { await navigator.clipboard.writeText(pre.textContent); } catch (e) {
        getSelection().selectAllChildren(pre);   // no clipboard here: leave it selected for the reader to copy
        done = "Selected";
      }
      b.classList.toggle("is-done", done === "Copied");
      M.morph(label, done);
      said.textContent = done === "Copied" ? "Code copied" : "Code selected";
      clearTimeout(timer);
      timer = setTimeout(() => { b.classList.remove("is-done"); M.morph(label, "Copy"); said.textContent = ""; }, 1800);
    });
    pre.before(wrap);
    wrap.append(b, pre);
    const fit = drawings.tabStop(pre, { role: "group", "aria-label": "Code, scrolls sideways" });
    document.fonts?.addEventListener("loadingdone", fit);   // a late font changes the code's width, not its box's
  });
})();
