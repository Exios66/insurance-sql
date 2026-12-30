#!/usr/bin/env node
/* Use the published pages' controls as a reader would, in Chromium, Firefox and WebKit:
   search, theme, quick menu, charts, copy buttons, text morphs and wide code, by pointer and
   by keyboard, on a desktop and a phone, with motion, with reduced motion and with no
   JavaScript.

   Needs Node 18+ and Playwright with its browsers (see check_console.cjs).

     make interface-check
     node scripts/check_interface.cjs chromium            one engine                  */
"use strict";
const fs = require("fs");
const http = require("http");
const path = require("path");
const playwright = require("playwright");

const DOCS = path.resolve(__dirname, "..", "docs");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".woff2": "font/woff2" };
const PAGES = ["index.html", "pricing.html", "ledger.html", "console.html", "performance.html"];
const DESKTOP = { viewport: { width: 1280, height: 900 } }, PHONE = { viewport: { width: 375, height: 812 }, hasTouch: true };

function serve() {
  const server = http.createServer((req, res) => {
    const file = path.join(DOCS, decodeURIComponent(new URL(req.url, "http://x").pathname));
    if (!file.startsWith(DOCS) || !fs.existsSync(file) || !fs.statSync(file).isFile()) { res.writeHead(404); return res.end(); }
    res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream" });
    fs.createReadStream(file).pipe(res);
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)));
}

async function check(engine, url, taken) {
  const failures = [];
  let browser;
  const expect = (ok, what) => { if (!ok) failures.push(`${engine}: ${what}`); };
  const open = async (name, options = {}, fontDelay = 0) => {
    const context = await browser.newContext({ ...DESKTOP, colorScheme: "light", ...options });
    context.setDefaultTimeout(LIMIT);
    const page = await context.newPage();
    // leaving a page before its cross-fade ends is not a fault, though Chromium reports it as one
    page.on("pageerror", (e) => { if (!/^Transition was (skipped|aborted)\b/.test(e.message)) failures.push(`${engine}: ${name}: page error: ${e.message}`); });
    if (fontDelay) await page.route("**/*.woff2", async (route) => { await new Promise((r) => setTimeout(r, fontDelay)); await route.continue(); });
    await page.goto(url + name);
    return page;
  };
  const until = async (page, fn, what, arg) => {
    try { await page.waitForFunction(fn, arg, { timeout: 5000 }); return true; } catch (e) {
      expect(false, e.name === "TimeoutError" ? what : `${what} (${e.message.split("\n")[0]})`);   // a crash is not a slow page
      return false;
    }
  };
  const focused = (page) => page.evaluate(() => document.activeElement.id || document.activeElement.className);

  // a click that cannot land should say so soon, not after Playwright's half minute
  const LIMIT = 8000;
  const each = (what, files, task) => Object.fromEntries(files.map((file) => [`${what}, ${file}`, () => task(file)]));
  const tasks = {
    async search() {
      const page = await open("index.html");
      await page.click("#finder-open");
      expect(await focused(page) === "finder-input", "opening the search does not focus its field");
      await until(page, () => document.querySelectorAll(".hit-row").length === 5, "an empty search does not offer the five pages");
      await page.keyboard.type("cape cod");
      await until(page, () => /Cape Cod/.test(document.querySelector('.hit-row[aria-selected="true"] b')?.textContent), "Cape Cod is not the first result");
      expect(await page.evaluate(() => document.getElementById(document.activeElement.getAttribute("aria-activedescendant"))?.getAttribute("aria-selected")) === "true",
        "the selected result is not announced");
      await page.keyboard.press("Enter");
      await until(page, () => location.hash === "#term-cape-cod", "Enter does not go to the selected result");
      await until(page, () => { const r = document.getElementById("term-cape-cod").getBoundingClientRect(); return r.top > 40 && r.bottom < innerHeight; },
        "the result is not scrolled into view");
      expect(await page.evaluate(() => { const at = document.activeElement;
        return at.id === "term-cape-cod" && getComputedStyle(at).outlineStyle === "solid"; }), "focus is not shown on the result");
      expect(await page.evaluate(() => !document.querySelector(".finder.is-open") && !document.querySelector(".toc").inert), "the search stays open after a result");
      await page.evaluate(() => document.activeElement.blur());
      await page.keyboard.press("/");
      expect(await focused(page) === "finder-input", "/ does not open the search");
      await page.keyboard.type("zzqq");
      await until(page, () => /Nothing matches/.test(document.getElementById("finder-note").textContent), "a search with no match says nothing");
      await page.keyboard.press("Escape");
      expect(await focused(page) === "finder-open", "Escape does not return focus to the search button");
      // a result on another page, opened by its kind
      await page.keyboard.press("Enter");
      await page.keyboard.type("gini query");
      await until(page, () => document.querySelector(".hit-row"), "no query found for gini");
      await page.click(".hit-row");
      await page.waitForURL(/console\.html#05_gini/).catch(() => expect(false, "a query result does not open the console"));
      await until(page, () => /Chapter 5/.test(document.getElementById("query-title").textContent), "the console does not open the query searched for");
      // the slash belongs to the SQL while the reader types there, and a query on this page opens in place
      await page.focus("#sql");
      await page.keyboard.press("/");
      expect(await focused(page) === "sql", "/ in the SQL editor opens the search");
      await page.keyboard.press("Control+k");
      await page.keyboard.type("benford query");
      await until(page, () => document.querySelector(".hit-row"), "no query found for Benford");
      await page.keyboard.press("Enter");
      await until(page, () => /Chapter 12/.test(document.getElementById("query-title").textContent), "a query on the open page is not chosen");
    },
    async indexRetry() {   // an index that arrives broken, or not at all, is fetched again on the next key
      const page = await open("index.html");
      for (const broken of [{ status: 200, contentType: "text/javascript", body: "" }, { status: 503, body: "" }]) {
        await page.reload();
        await page.route("**/search-index.js", (route) => route.fulfill(broken));
        await page.click("#finder-open");
        await until(page, () => /did not load/.test(document.getElementById("finder-note").textContent), "a failed index is not reported");
        await page.unroute("**/search-index.js");
        await page.keyboard.type("cape cod");
        await until(page, () => document.querySelector(".hit-row"), `search does not recover from a failed index (${broken.status})`);
      }
    },
    async forcedColours() {   // forced colours hold still too, scrolling included
      const page = await open("index.html", { forcedColors: "active" });
      if (!await page.evaluate(() => matchMedia("(forced-colors: active)").matches)) return;   // this engine cannot emulate them
      expect(await page.evaluate(() => getComputedStyle(document.documentElement).scrollBehavior) === "auto", "forced colours still scroll smoothly");
    },
    async theme() {
      const page = await open("index.html");
      const back = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
      const light = await back();
      await page.click("#theme-toggle");
      await until(page, (was) => getComputedStyle(document.body).backgroundColor !== was, "the theme button changes nothing", light);
      expect(await page.getAttribute("#theme-toggle", "aria-label") === "Switch to light theme", "the theme button's label is stale");
      await page.goto(url + "pricing.html");
      expect(await page.evaluate(() => document.documentElement.dataset.theme) === "dark", "the theme is not kept on the next page");
    },
    async quickMenu() {
      for (const size of [DESKTOP, PHONE]) {
        const page = await open("pricing.html", size);
        expect(await page.evaluate(() => document.getElementById("quick").inert), "the quick menu can be reached before it shows");
        await page.evaluate(() => scrollTo({ top: 1600, behavior: "instant" }));
        await until(page, () => document.querySelector(".quick.is-on"), "the quick menu does not appear on scrolling");
        await page.click("#quick-toggle");
        await page.waitForTimeout(700);
        const inside = await page.evaluate(() => [...document.querySelectorAll("#quick-list a, #quick-list button")]
          .every((e) => { const r = e.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight && r.height >= 44; }));
        expect(inside, "a quick menu item is off screen or under 44 px");
        await page.keyboard.press("ArrowUp");
        expect(await focused(page) === "quick-top", "the arrow keys do not move through the quick menu");
        await page.keyboard.press("Escape");
        await until(page, () => document.getElementById("quick-list").hidden, "Escape does not close the quick menu");
        expect(await focused(page) === "quick-toggle", "Escape does not return focus to the quick menu's button");
        // opening while it is still closing must leave it open and usable
        await page.evaluate(() => { const b = document.getElementById("quick-toggle"); b.click(); b.click(); b.click(); });
        await page.waitForTimeout(700);
        expect(await page.evaluate(() => { const l = document.getElementById("quick-list"); return !l.hidden && !l.inert; }), "a quick double press leaves the menu stuck");
        await page.click("#quick-search");
        expect(await focused(page) === "finder-input", "Search in the quick menu does not open the search");
        await until(page, () => { const r = document.getElementById("finder-input").getBoundingClientRect(); return r.top >= 0 && r.bottom < innerHeight; },
          "the search opened from the quick menu is off screen");
      }
    },
    async quickMenuShort() {   // a phone on its side, or a page zoomed to 400%: every item can still be brought into view
      for (const viewport of [{ width: 568, height: 320 }, { width: 320, height: 256 }]) {
        const page = await open("pricing.html", { viewport });
        await page.evaluate(() => scrollTo({ top: 1600, behavior: "instant" }));
        await until(page, () => document.querySelector(".quick.is-on"), "the quick menu does not appear on scrolling");
        await page.click("#quick-toggle");
        await page.waitForTimeout(700);
        const lost = [];
        for (let i = 0; i < await page.locator("#quick-list li").count(); i++) {   // up the list, as the arrow key goes
          await page.keyboard.press("ArrowUp");
          const seen = await page.waitForFunction(() => {
            const e = document.activeElement, r = e.getBoundingClientRect(), hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            return e.closest("#quick-list") && r.left >= 0 && r.right <= innerWidth && hit && e.contains(hit);
          }, null, { timeout: 1500 }).catch(() => null);
          if (!seen) lost.push(await page.evaluate(() => document.activeElement.textContent.trim()));
        }
        expect(!lost.length, `at ${viewport.width} by ${viewport.height} px the quick menu hides ${lost.join(", ")}`);
      }
    },
    async enlarge() {
      for (const [name, size] of [["index.html", DESKTOP], ["index.html", PHONE], ["pricing.html", DESKTOP], ["ledger.html", PHONE]]) {
        const page = await open(name, size);
        const count = await page.locator(".enlarge").count();
        expect(count === await page.locator("main figure").count(), `${name}: a chart has no enlarge button`);
        for (let i = 0; i < count; i++) {
          const button = page.locator(".enlarge").nth(i), what = await button.getAttribute("aria-label");
          await button.scrollIntoViewIfNeeded();
          await page.evaluate(() => {   // the narrowest the sheet gets on its way, as a share of its own width
            window.narrowest = 1;
            const look = () => {
              const sheet = document.querySelector("dialog[open] .lightbox-sheet");
              if (sheet) window.narrowest = Math.min(window.narrowest, sheet.getBoundingClientRect().width / sheet.offsetWidth);
              if (!sheet || sheet.getAnimations().length) requestAnimationFrame(look);
            };
            look();
          });
          await button.click();
          await until(page, () => document.querySelector("dialog.is-shown") && !document.querySelector(".lightbox-sheet").getAnimations().length, `${what}: does not open`);
          expect(await page.evaluate(() => window.narrowest) > 0.85, `${what}: opens with more than a slight lean`);
          expect(await page.evaluate(() => !!document.activeElement.closest("dialog")), `${what}: focus is not in the enlarged chart`);
          const state = await page.evaluate(() => ({ svg: document.querySelectorAll(".lightbox-chart svg").length,
            seen: getComputedStyle(document.querySelector(".lightbox-sheet")).opacity, tip: !!document.querySelector("dialog .tooltip") }));
          expect(state.svg > 0 && state.seen === "1" && state.tip, `${what}: is empty or hidden`);
          const same = await page.evaluate((n) => {
            const data = (box) => [...box.querySelectorAll("details.table-view")].map((d) => d.textContent).join();
            const small = data(document.querySelectorAll("main figure")[n]);
            return small && small === data(document.querySelector(".lightbox-chart"));
          }, i);
          expect(same, `${what}: the enlarged chart shows other data`);
          if (i === 1 && name === "index.html") {   // choosing another book keeps the drawing's scale
            const width = () => page.evaluate(() => document.querySelector(".lightbox-chart rect.cell").getBoundingClientRect().width);
            const before = await width();
            await page.locator(".lightbox-chart .controls button").nth(1).click();
            expect(Math.abs(await width() - before) < 0.5, "the enlarged triangle changes size with the book");
          }
          await page.keyboard.press("Escape");
          await until(page, () => !document.querySelector("dialog[open]"), `${what}: does not close`);
          await until(page, (l) => document.activeElement.getAttribute("aria-label") === l && !document.querySelector("dialog .tooltip"),
            `${what}: focus or the tooltip is not returned`, what);
        }
      }
    },
    async labels() {
      const page = await open("console.html");
      const copy = page.locator(".copy").first();
      await copy.scrollIntoViewIfNeeded();
      await copy.click();
      await until(page, () => /^(Copied|Selected)$/.test(document.querySelector(".copy-label").textContent), "the copy button does not confirm");
      await until(page, () => !document.querySelector(".morph"), "a finished morph leaves its letters behind");
      await until(page, () => document.querySelector(".copy-label").textContent === "Copy", "the copy button does not reset");
    },
    ...each("charts", ["index.html", "pricing.html", "ledger.html"], async (file) => {   // every chart is one Tab stop, read by arrow keys: a screen reader finds it, its value, and hears each step once
      for (const size of [DESKTOP, PHONE]) {
        const name = `${file} at ${size.viewport.width} px`;
        const page = await open(file, { ...size, reducedMotion: "reduce" }), sliders = page.locator('main [role="slider"]'), count = await sliders.count();
        const charts = await page.evaluate(() => ({ drawn: document.querySelectorAll("main svg.chart").length,
          stops: document.querySelectorAll('main svg.chart [tabindex="0"], main svg.chart[tabindex="0"]').length }));
        expect(count > 0 && count === charts.drawn, `${name}: ${count} of ${charts.drawn} charts can be read by arrow keys`);
        expect(charts.stops === charts.drawn, `${name}: ${charts.drawn} charts take ${charts.stops} Tab stops`);
        for (let i = 0; i < count; i++) {
          const slider = sliders.nth(i), what = `${name}: chart slider ${i + 1}`;
          const read = () => slider.evaluate((e) => ({ now: +e.getAttribute("aria-valuenow"), max: +e.getAttribute("aria-valuemax"),
            text: e.getAttribute("aria-valuetext") || "", name: e.getAttribute("aria-label"), image: !!e.closest('[role="img"], [aria-hidden="true"]'),
            tip: document.querySelector(".tooltip").getAttribute("aria-live"), shown: document.querySelector(".tooltip").style.display === "block" }));
          const first = await read();
          expect(first.now === 1 && first.text && first.name, `${what} has no name or value until it is used`);
          expect(!first.image, `${what} is inside an image, which can hide it from screen readers`);
          await slider.focus();
          await page.keyboard.press("ArrowRight");
          const next = await read();
          expect(next.now === 2 && next.text !== first.text && !/[<>&·]/.test(next.text), `${what} does not say its new value plainly`);
          expect(next.tip === "off", `${what} is read twice, by its value and by the tooltip`);
          await page.keyboard.press("End");
          const end = await read();
          expect(end.now === end.max && end.shown, `${what} does not reach the end, or shows nothing there`);
          expect(await slider.evaluate((e) => { const r = e.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight; }), `${what} steps out of view`);
          await page.keyboard.press("Escape");
          expect(!(await read()).shown, `${what}: Escape does not put the tooltip away`);
          // by pointer alone nothing is focused, so the tooltip has to speak
          await slider.evaluate((e) => { e.blur(); e.scrollIntoView({ block: "center" }); });
          const box = await slider.evaluate((e) => { const m = e.classList.contains("stepper") ? e.ownerSVGElement.querySelector(".hit") : e; m.scrollIntoView({ block: "center" });
            const r = m.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; });
          await page.mouse.move(...box);
          const hover = await read();
          expect(hover.shown && hover.tip === "polite", `${what}: a value read by pointer is not shown and announced`);
          await page.evaluate(() => { window.words = document.querySelector(".tooltip").firstChild; });
          await page.mouse.move(box[0], box[1] + 1);   // down: a pixel across can be the next point
          expect(await page.evaluate(() => window.words === document.querySelector(".tooltip").firstChild), `${what}: moving within one mark says it again`);
          await page.mouse.move(0, 0);
        }
        if (engine === "chromium") {   // and in the tree the browser hands to a screen reader
          const cdp = await page.context().newCDPSession(page), { nodes } = await cdp.send("Accessibility.getFullAXTree");
          const heard = nodes.filter((n) => !n.ignored && n.role.value === "slider" && n.name.value && n.value !== undefined);
          expect(heard.length === count, `${name}: a screen reader is given ${heard.length} of ${count} chart sliders`);
        }
        await page.context().close();
      }
    }),
    async triangle() {   // a grid: Up and Down change row, and a pointer and the keyboard share one place in it
      const page = await open("index.html"), triangle = page.locator('#triangle [role="slider"]');
      const cell = () => triangle.getAttribute("aria-valuetext");
      await triangle.focus();
      const year = +(await cell()).match(/year (\d{4})/)[1];
      await page.keyboard.press("ArrowDown");
      expect((await cell()).startsWith(`Accident year ${year + 1}, development year 1.`), "the triangle's Down key does not go down a row");
      expect(await page.evaluate(() => getComputedStyle(document.querySelector("#triangle .ring-band")).stroke !== "none"), "the focus ring has no pale band, so it is lost on dark cells");
      await page.locator("#triangle .hit:not([role])").nth(34).click();
      expect((await cell()).startsWith(`Accident year ${year + 3}, development year 5.`), "choosing a cell by pointer does not move the triangle's slider");
      expect(await triangle.evaluate((e) => e === document.activeElement), "choosing a cell by pointer does not leave the keyboard there");
      const chosen = await page.locator("#triangle .hit:not([role])").nth(34).boundingBox();
      await page.mouse.move(chosen.x + chosen.width / 2 + 3, chosen.y + chosen.height / 2 + 3);
      expect(await page.getAttribute(".tooltip", "aria-live") === "off", "moving within a chosen cell says it again");
      await page.locator("#triangle .controls button").nth(1).click();
      expect(await triangle.count() === 1 && +await triangle.getAttribute("aria-valuenow") === 1, "another book's triangle has no slider");
      await page.locator("#triangle .enlarge").click();
      await until(page, () => document.querySelector('dialog[open] [role="slider"][aria-valuetext]'), "an enlarged triangle has no slider");
    },
    ...each("code and tables", PAGES, async (name) => {   // code that is too wide can be scrolled by keyboard, and every table says which column a header heads
      for (const size of [DESKTOP, PHONE]) {
        const page = await open(name, size, 400);   // late fonts: the code is measured before they arrive, and again after
        await page.evaluate(() => document.fonts.ready);
        await page.evaluate(() => document.querySelectorAll("details").forEach((d) => { d.open = true; }));
        const stuck = () => [...document.querySelectorAll("main pre")].filter((e) => e.scrollWidth > e.clientWidth
          ? e.tabIndex !== 0 || !e.getAttribute("aria-label") : e.hasAttribute("tabindex")).length;
        await until(page, `(${stuck})() === 0`, `${name}: at ${size.viewport.width} px, code that scrolls cannot be reached by keyboard, or code that does not scroll takes a Tab stop`);
        const idle = () => [...document.querySelectorAll(".table-scroll")].filter((e) => (e.scrollWidth > e.clientWidth || e.scrollHeight > e.clientHeight) !== (e.tabIndex === 0)).length;
        await until(page, `(${idle})() === 0`, `${name}: at ${size.viewport.width} px, a table that scrolls cannot be reached by keyboard, or one that does not scroll takes a Tab stop`);
        expect(await page.evaluate(() => document.querySelectorAll("main th:not([scope])").length) === 0, `${name}: table headers without a scope`);
        await page.context().close();
      }
    }),
    ...each("page tabs", PAGES, async (name) => {   // one tidy row at every width, with the open page's tab in view
      const page = await open(name);
      for (const width of [1280, 1024, 800, 375, 320]) {
        await page.setViewportSize({ width, height: 800 });
        const row = () => {
          const nav = document.querySelector(".cases"), box = nav.getBoundingClientRect(), tabs = [...nav.children];
          const lines = (e) => e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).lineHeight);
          const here = nav.querySelector("[aria-current]").getBoundingClientRect();
          return { rows: new Set(tabs.map((a) => Math.round(a.getBoundingClientRect().top))).size,
            wraps: tabs.flatMap((a) => [...a.querySelectorAll("b, a > span")]).some((e) => lines(e) > 1.5),
            seen: here.left >= box.left - 1 && here.right <= box.right + 1, fits: nav.scrollWidth <= nav.clientWidth,
            up: getComputedStyle(nav).overflowY !== "visible" && nav.scrollHeight > nav.clientHeight, over: document.documentElement.scrollWidth > document.documentElement.clientWidth };
        };
        const what = `${name} at ${width} px: the page tabs`;
        await until(page, `(${row})().seen`, `${what} hide the open page's`);
        const r = await page.evaluate(row);
        expect(r.rows === 1 && !r.wraps, `${what} are not one row of single lines`);
        expect(!r.over && !r.up, `${what} make something scroll that should not`);
        if (width >= 1024) expect(r.fits, `${what} do not all fit`);
        await page.locator(".cases a").first().focus();
        const whole = () => {
          const a = document.activeElement.getBoundingClientRect(), nav = document.activeElement.closest(".cases"), box = nav?.getBoundingClientRect();
          return !!nav && a.left >= box.left + (nav.scrollLeft > 1 ? 28 : -1) && a.right <= box.right - (nav.scrollLeft + nav.clientWidth < nav.scrollWidth - 1 ? 28 : -1);
        };
        for (let i = 1; i < 5; i++) {
          await page.keyboard.press(engine === "webkit" ? "Alt+Tab" : "Tab");
          await until(page, `(${whole})()`, `${what} leave one cut off or faded when it is reached by keyboard`);
        }
        await page.locator(name === "performance.html" ? ".cases a >> nth=0" : ".cases a >> nth=4").focus();   // the end furthest from the open page's
        await page.setViewportSize({ width: width - 10, height: 800 });
        await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
        await until(page, `(${whole})()`, `${what} lose the one in use when the window is resized`);
        await page.evaluate(() => document.activeElement.blur());   // the next width starts from the open page's
      }
    }),
    async calm() {   // reduced motion: the same controls, with nothing moving
      const page = await open("index.html", { reducedMotion: "reduce" });
      const moving = () => page.evaluate(() => document.getAnimations().length + document.querySelectorAll(".morph").length);
      await page.click("#finder-open");
      expect(await moving() === 0, "the search moves under reduced motion");
      await page.keyboard.press("Escape");
      await page.locator("#triangle .controls button").nth(1).click();
      expect(await moving() === 0, "figures morph under reduced motion");
      await page.locator(".enlarge").first().click();
      expect(await page.evaluate(() => document.querySelector("dialog").open) && await moving() === 0, "a chart opens with motion under reduced motion");
      await page.keyboard.press("Escape");
      await until(page, () => !document.querySelector("dialog[open]"), "a chart does not close under reduced motion");
      await page.click("#quick-toggle");
      expect(await moving() === 0, "the quick menu moves under reduced motion");
      await page.click("#quick-toggle");
      await until(page, () => document.getElementById("quick-list").hidden, "the quick menu does not close under reduced motion");
    },
    async pages() {
      for (const name of PAGES) for (const size of [DESKTOP, PHONE, { viewport: { width: 320, height: 640 } }]) {
        const page = await open(name, size);
        await page.waitForLoadState("load");
        const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        expect(over <= 0, `${name} at ${size.viewport.width} px scrolls sideways by ${over} px`);
        await page.click("#finder-open");
        await page.waitForTimeout(500);
        const fits = await page.evaluate(() => { const r = document.querySelector(".finder-box").getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.width > 180; });
        expect(fits, `${name} at ${size.viewport.width} px: the open search does not fit`);
        await page.context().close();
      }
      const bare = await open("index.html", { javaScriptEnabled: false });
      expect(!await bare.locator(".tools").isVisible() && !await bare.locator("#quick").isVisible(), "without JavaScript, dead controls show");
    },
  };
  browser = await playwright[engine].launch();
  for (const [name, task] of Object.entries(tasks)) {
    if (taken.has(name)) continue;
    taken.add(name);
    await task().catch((e) => failures.push(`${engine}: ${name}: ${e.message.split("\n")[0]}`));
    for (const context of browser.contexts()) await context.close();
  }
  await browser.close();
  return failures;
}

(async () => {
  const engines = process.argv.length > 2 ? process.argv.slice(2) : ["chromium", "firefox", "webkit"];
  const server = await serve(), url = `http://127.0.0.1:${server.address().port}/`;
  // four workers an engine share its tasks: all at once, page loads crowd each other past the limit. Each
  // has a browser of its own, as pages in one Firefox compete for the keyboard's focus
  const failures = (await Promise.all(engines.flatMap((e) => { const taken = new Set(); return [1, 2, 3, 4].map(() => check(e, url, taken)); }))).flat();
  server.close();
  console.log(failures.length ? `${failures.length} failed:\n  ${failures.join("\n  ")}` : `every control works in ${engines.join(", ")}`);
  process.exit(failures.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
