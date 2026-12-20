#!/usr/bin/env node
/* Check the published SQL console in a real browser: serve docs/, open console.html in
   headless Chromium, run every casebook query through the page's own Run button on
   DuckDB-WASM, and compare each result with the one DuckDB gives outside the browser
   (scripts/casebook_results.py). Numbers must agree to a relative 1e-9.

   Needs Node 18+, Playwright with Chromium, and network access to cdn.jsdelivr.net. Install
   Playwright in the repository (npm install --no-save playwright, then
   npx playwright install chromium); `make console-check` also finds a global install
   (npm install -g playwright), as it adds `npm root -g` to NODE_PATH.

     make console-check
     node scripts/check_console.cjs build/casebook_expected.json            */
"use strict";
const fs = require("fs");
const http = require("http");
const path = require("path");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..");
const DOCS = path.join(ROOT, "docs");
const expectedPath = path.resolve(process.argv[2] || path.join(ROOT, "build", "casebook_expected.json"));
const expected = JSON.parse(fs.readFileSync(expectedPath, "utf8"));
const REL_TOL = 1e-9;
const TYPES = { ".html": "text/html", ".parquet": "application/octet-stream", ".woff2": "font/woff2" };

/* GitHub Pages answers HTTP range requests, and DuckDB-WASM reads Parquet through them,
   so this server does too. */
function serve() {
  const server = http.createServer((req, res) => {
    const file = path.join(DOCS, decodeURIComponent(new URL(req.url, "http://x").pathname));
    if (!file.startsWith(DOCS) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
      res.writeHead(404);
      return res.end();
    }
    const size = fs.statSync(file).size;
    const head = { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream", "Accept-Ranges": "bytes" };
    const m = /^bytes=(\d*)-(\d*)$/.exec(req.headers.range || "");
    let start = 0, end = size - 1, code = 200;
    if (m) {
      code = 206;
      if (m[1] === "") start = Math.max(0, size - Number(m[2]));
      else { start = Number(m[1]); if (m[2] !== "") end = Math.min(Number(m[2]), size - 1); }
      head["Content-Range"] = `bytes ${start}-${end}/${size}`;
    }
    head["Content-Length"] = end - start + 1;
    res.writeHead(code, head);
    if (req.method === "HEAD") return res.end();
    fs.createReadStream(file, { start, end }).pipe(res);
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)));
}

function same(a, b) {
  if (a === null || b === null) return a === b;
  if (typeof a === "number" && typeof b === "number") {
    return Math.abs(a - b) <= Math.max(REL_TOL * Math.max(Math.abs(a), Math.abs(b)), 1e-12);
  }
  return a === b;
}

(async () => {
  const server = await serve();
  const url = `http://127.0.0.1:${server.address().port}/console.html`;
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(url);
  const stems = await page.evaluate(() => window.CASE_DATA.queries.map((q) => q.stem));
  const missing = Object.keys(expected).filter((s) => !stems.includes(s));
  let failures = missing.length ? [`the page lacks ${missing.join(", ")}`] : [];
  for (const stem of stems) {
    await page.click(`.ch-list a[data-stem="${stem}"]`, { force: true });
    const focused = await page.evaluate(() => document.activeElement && document.activeElement.id);
    if (focused !== "query-title") failures.push(`${stem}: focus went to ${focused || "nothing"}, not the query title`);
    await page.click("#run");
    await page.waitForFunction((s) => (window.casebookConsole && window.casebookConsole.stem === s
      && !document.getElementById("run").disabled) || !document.getElementById("run-error").hidden,
      stem, { timeout: 180000 });
    // every row, not only the ones the page shows
    const got = await page.evaluate(() => ({ ...window.casebookConsole, rows: window.casebookConsole.allRows(),
      error: document.getElementById("run-error").textContent, status: document.getElementById("status").textContent }));
    const want = expected[stem];
    const problems = [];
    if (got.error) problems.push(got.error);
    else if (!want) problems.push("no expected result");
    else {
      if (JSON.stringify(got.columns) !== JSON.stringify(want.columns)) problems.push("columns differ");
      if (got.numRows !== want.rows.length || got.rows.length !== want.rows.length) {
        problems.push(`${got.numRows} rows, expected ${want.rows.length}`);
      } else {
        got.rows.forEach((row, i) => row.forEach((v, j) => {
          if (problems.length < 5 && !same(v, want.rows[i][j])) {
            problems.push(`row ${i + 1} ${want.columns[j]}: ${v} in the browser, ${want.rows[i][j]} outside`);
          }
        }));
      }
    }
    console.log(`${problems.length ? "FAIL" : "ok  "} ${stem}: ${problems.length ? problems.join("; ") : got.status}`);
    if (problems.length) failures.push(stem);
  }
  // a section anchor scrolls the page and leaves the open query and its result alone
  const last = stems[stems.length - 1];
  await page.evaluate(() => { location.hash = "tables"; });
  await page.waitForFunction(() => location.hash === "#tables");
  await page.waitForTimeout(100);
  const after = await page.evaluate(() => ({ stem: document.getElementById("sql").dataset.stem,
    shown: !document.getElementById("result").hidden }));
  if (after.stem !== last || !after.shown) failures.push(`#tables replaced the open query with ${after.stem}`);

  // a result may repeat a column name; each cell must still come from its own column
  await page.evaluate(() => { window.casebookConsole = null; });
  await page.fill("#sql", "select 1 as x, 2 as x");
  await page.click("#run");
  await page.waitForFunction(() => window.casebookConsole && !document.getElementById("run").disabled);
  const dup = await page.evaluate(() => JSON.stringify(window.casebookConsole.allRows()));
  if (dup !== "[[1,2]]") failures.push(`select 1 as x, 2 as x gave ${dup}`);
  if (errors.length) failures.push(...errors.map((e) => `page error: ${e}`));

  // if DuckDB's worker script cannot load, the reader gets an error and a working Run button
  const blocked = await browser.newContext();
  await blocked.route(/duckdb-browser-.*worker\.js/, (r) => r.abort());
  const page2 = await blocked.newPage();
  await page2.goto(url);
  await page2.click("#run");
  try {
    await page2.waitForFunction(() => !document.getElementById("run").disabled
      && !document.getElementById("run-error").hidden, null, { timeout: 30000 });
  } catch {
    failures.push("with the worker script blocked, Run stayed disabled and no error showed");
  }
  // and once the script can load, the next run starts a fresh engine and succeeds
  await blocked.unrouteAll();
  await page2.click("#run");
  try {
    await page2.waitForFunction(() => window.casebookConsole && !document.getElementById("run").disabled,
      null, { timeout: 60000 });
  } catch {
    failures.push("after the worker script was unblocked, the next run did not succeed");
  }
  await blocked.close();

  // if the browser refuses to create the worker at all, the same holds, and its Blob URL is revoked
  const refused = await browser.newContext();
  await refused.addInitScript(() => {
    const made = new Set(), create = URL.createObjectURL, revoke = URL.revokeObjectURL;
    URL.createObjectURL = (b) => { const u = create(b); made.add(u); return u; };
    URL.revokeObjectURL = (u) => { made.delete(u); return revoke(u); };
    window.liveBlobUrls = () => made.size;
    window.Worker = class { constructor() { throw new Error("workers are not allowed here"); } };
  });
  const page3 = await refused.newPage();
  await page3.goto(url);
  await page3.click("#run");
  try {
    await page3.waitForFunction(() => !document.getElementById("run").disabled
      && !document.getElementById("run-error").hidden, null, { timeout: 30000 });
    const live = await page3.evaluate(() => window.liveBlobUrls());
    if (live) failures.push(`with no worker allowed, ${live} Blob URL(s) were left unrevoked`);
  } catch {
    failures.push("with no worker allowed, Run stayed disabled and no error showed");
  }
  await refused.close();
  await browser.close();
  server.close();
  console.log(failures.length ? `${failures.length} failed: ${failures.join(", ")}` : `all ${stems.length} queries agree`);
  process.exit(failures.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
