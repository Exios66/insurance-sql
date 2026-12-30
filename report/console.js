/* Loss Ledger SQL console. The casebook queries and the table names come from
   window.CASE_DATA; DuckDB-WASM is imported from jsDelivr, at the pinned release, only when
   a reader first runs a query. Each published Parquet file is registered by URL and named
   as a view, so a query reads it by its console name and DuckDB fetches only the byte
   ranges it needs. */
(function () {
  "use strict";
  const D = window.CASE_DATA, M = window.LedgerMotion;
  const byStem = new Map(D.queries.map((q) => [q.stem, q]));
  const $ = (id) => document.getElementById(id);
  const editor = $("sql"), runBtn = $("run"), restoreBtn = $("restore"), status = $("status");
  const errorBox = $("run-error"), result = $("result"), chapters = $("chapters");
  const links = [...document.querySelectorAll(".ch-list a[data-stem]")];
  const wide = matchMedia("(min-width: 1000px)");
  const ROW_LIMIT = 500;
  const idleStatus = status.textContent;
  const READY = "Ready. Run the query, or edit it first.";
  const edits = new Map();   // stem -> the reader's edited text, kept while they browse
  let current = null, engine = null, running = false;

  if (/Mac|iPhone|iPad/.test(navigator.platform)) $("kbd-hint").textContent = "or press ⌘ + Enter";

  /* ---------- choosing a query ---------- */
  function fit() {
    const lines = editor.value.split("\n").length;
    editor.rows = Math.max(12, Math.min(lines + 1, wide.matches ? 34 : 22));
  }
  function syncRestore() { restoreBtn.disabled = editor.value === byStem.get(current).sql; }

  function select(stem, fromHash) {
    if (!byStem.has(stem)) stem = D.queries[0].stem;
    if (current === stem) return;
    if (current) edits.set(current, editor.value);
    current = stem;
    const q = byStem.get(stem);
    const title = `Chapter ${q.chapter}. ${q.title}`;
    if (fromHash) $("query-title").textContent = title; else M.morph($("query-title"), title);
    $("query-meta").innerHTML = q.meta;   // built at publish time from the casebook's own header
    const note = $("query-note");
    note.textContent = q.note;
    note.hidden = !q.note;
    editor.value = edits.has(stem) ? edits.get(stem) : q.sql;
    editor.dataset.stem = stem;
    editor.scrollTop = 0;
    fit();
    syncRestore();
    links.forEach((a) => (a.dataset.stem === stem ? a.setAttribute("aria-current", "true") : a.removeAttribute("aria-current")));
    clearResult();
    if (!running) status.textContent = engine ? READY : idleStatus;
    if (!fromHash && location.hash !== "#" + stem) history.replaceState(null, "", "#" + stem);
  }

  links.forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault();
    select(a.dataset.stem);
    const title = $("query-title");
    if (!wide.matches) { chapters.open = false; title.scrollIntoView({ block: "start" }); }
    title.focus({ preventScroll: true });   // the new title and its tables are read first, then the SQL
  }));
  // section anchors (#tables, #main, …) only scroll; a query stem in the hash opens that query
  window.addEventListener("hashchange", () => {
    const h = location.hash.slice(1);
    if (byStem.has(h)) select(h, true);
  });
  function layout() { chapters.open = wide.matches; }
  wide.addEventListener("change", () => { layout(); fit(); });

  editor.addEventListener("input", syncRestore);
  editor.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); }
  });
  restoreBtn.addEventListener("click", () => {
    editor.value = byStem.get(current).sql;
    edits.delete(current);
    fit();
    syncRestore();
    editor.focus();
  });
  runBtn.addEventListener("click", run);

  /* ---------- the engine ---------- */
  function start() {
    if (!engine) {
      engine = (async () => {
        const duckdb = await import(`https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@${D.duckdb_wasm}/+esm`);
        const bundle = await duckdb.selectBundle(duckdb.getJsDelivrBundles());
        // a same-origin worker that loads the CDN script, as DuckDB-WASM's docs recommend
        const workerUrl = URL.createObjectURL(
          new Blob([`importScripts("${bundle.mainWorker}");`], { type: "text/javascript" }));
        let worker = null;
        try {
          worker = new Worker(workerUrl);   // can throw, for instance where blob: workers are not allowed
          // DuckDB-WASM drops its pending calls when the worker fails without rejecting them,
          // so a worker that cannot load its script would leave startup waiting for ever
          const workerFailed = new Promise((_, reject) => worker.addEventListener("error", (e) => {
            reject(new Error(e.message || "its worker script did not load"));
          }, { once: true }));
          const db = new duckdb.AsyncDuckDB(new duckdb.VoidLogger(), worker);
          return await Promise.race([workerFailed, (async () => {
            await db.instantiate(bundle.mainModule, bundle.pthreadWorker);
            // numbers arrive as JavaScript numbers; the warehouse compares them to 1e-9 anyway
            await db.open({ query: { castBigIntToDouble: true, castDecimalToDouble: true } });
            const conn = await db.connect();
            for (const t of D.tables) {
              const url = new URL(`data/${t}.parquet`, location.href).href;
              await db.registerFileURL(`${t}.parquet`, url, duckdb.DuckDBDataProtocol.HTTP, false);
              await conn.query(`create view ${t} as select * from '${t}.parquet'`);
            }
            const version = (await conn.query("select version() as v")).toArray()[0].v;
            return { conn, version };
          })()]);
        } catch (e) {
          if (worker) worker.terminate();   // the next run starts a fresh worker
          throw e;
        } finally {
          URL.revokeObjectURL(workerUrl);
        }
      })();
      engine.catch(() => { engine = null; });   // let the next run try again
    }
    return engine;
  }

  /* ---------- running ---------- */
  function clearResult() {
    result.hidden = true;
    errorBox.hidden = true;
    errorBox.textContent = "";
  }

  /* the button's icon and label follow the query: play, working, and a tick when rows arrive */
  const runLabel = $("run-label");
  let settle;
  function runState(state) {
    clearTimeout(settle);
    runBtn.dataset.state = state;
    $("sheet").classList.toggle("is-running", state === "running");
    M.morph(runLabel, state === "running" ? "Running" : "Run query");
    if (state === "done") settle = setTimeout(() => { runBtn.dataset.state = "idle"; }, 1600);
  }

  async function run() {
    if (running) return;
    running = true;
    runBtn.disabled = true;
    let outcome = "idle";
    runState("running");
    clearResult();
    const stem = current, sql = editor.value;
    let started = false;
    try {
      status.textContent = engine ? "Running…" : "Starting DuckDB…";
      const { conn, version } = await start();
      started = true;
      status.textContent = "Running…";
      const t0 = performance.now();
      const table = await conn.query(sql);
      const seconds = (performance.now() - t0) / 1000;
      if (stem !== current) { status.textContent = READY; return; }   // the reader moved on while it ran
      show(table, stem);
      outcome = "done";
      const n = table.numRows;
      status.textContent = `${n.toLocaleString("en-US")} ${n === 1 ? "row" : "rows"} in ` +
        `${seconds < 10 ? seconds.toFixed(2) : seconds.toFixed(1)} s, on DuckDB ${version} in this browser.`;
    } catch (e) {
      if (stem !== current) { status.textContent = engine ? READY : idleStatus; return; }
      const message = String((e && e.message) || e).trim();
      errorBox.textContent = started
        ? `DuckDB could not run this query. ${message}`
        : `DuckDB could not start in this browser: ${message.replace(/\.+$/, "")}. It loads from cdn.jsdelivr.net; if that is ` +
          "blocked, download the tables below and run the query with DuckDB on your own machine.";
      errorBox.hidden = false;
      status.textContent = started ? "The query did not run. Fix it, or restore the casebook version." :
        "DuckDB did not start.";
    } finally {
      running = false;
      runBtn.disabled = false;
      runState(outcome);
    }
  }

  /* ---------- the result ---------- */
  const NUMERIC = /^(Int|Uint|Float|Decimal)/;
  function kindOf(type) {
    const t = String(type);
    if (t.startsWith("Date")) return "date";
    if (t.startsWith("Timestamp")) return "timestamp";
    if (NUMERIC.test(t)) return "number";
    return "text";
  }
  function plain(v, kind) {
    if (v === null || v === undefined) return null;
    if (kind === "date") return new Date(Number(v)).toISOString().slice(0, 10);
    if (kind === "timestamp") return new Date(Number(v)).toISOString().replace("T", " ").replace(/\.000Z$|Z$/, "");
    if (typeof v === "bigint") return Number(v);
    if (v instanceof Uint8Array) return `(${v.length} bytes)`;
    if (typeof v === "object") return JSON.stringify(v, (_, x) => (typeof x === "bigint" ? Number(x) : x));
    return v;
  }
  function shown(v) {
    if (v === null) return "NULL";
    if (typeof v === "boolean") return String(v);
    if (typeof v !== "number") return String(v);
    if (!isFinite(v) || Number.isInteger(v)) return String(v);
    const a = Math.abs(v);
    return a < 1e-4 || a >= 1e15 ? v.toExponential(4) : String(+v.toFixed(6));
  }

  // by column position, not name: a result may repeat a name (select 1 as x, 2 as x)
  function cells(table, fields, kinds, limit) {
    const cols = fields.map((_, i) => table.getChildAt(i));
    const n = Math.min(table.numRows, limit);
    const out = new Array(n);
    for (let r = 0; r < n; r++) out[r] = cols.map((c, i) => plain(c.get(r), kinds[i]));
    return out;
  }

  function show(table, stem) {
    const fields = table.schema.fields;
    const kinds = fields.map((f) => kindOf(f.type));
    const head = result.querySelector("thead"), body = result.querySelector("tbody");
    head.textContent = body.textContent = "";
    const tr = head.insertRow();
    fields.forEach((f, i) => {
      const th = document.createElement("th");
      th.scope = "col";
      th.textContent = f.name;
      if (kinds[i] === "number") th.className = "num";
      tr.appendChild(th);
    });
    const rows = cells(table, fields, kinds, ROW_LIMIT);
    const frag = document.createDocumentFragment();
    for (const r of rows) {
      const row = document.createElement("tr");
      r.forEach((v, i) => {
        const td = document.createElement("td");
        td.textContent = shown(v);
        if (kinds[i] === "number") td.className = "num";
        if (v === null) td.classList.add("null");
        row.appendChild(td);
      });
      frag.appendChild(row);
    }
    body.appendChild(frag);
    const n = table.numRows;
    $("result-caption").textContent = n > ROW_LIMIT
      ? `The first ${ROW_LIMIT.toLocaleString("en-US")} of ${n.toLocaleString("en-US")} rows`
      : `${n.toLocaleString("en-US")} ${n === 1 ? "row" : "rows"}`;
    result.hidden = false;
    // what the last run returned, for scripts/check_console.cjs
    window.casebookConsole = { stem, columns: fields.map((f) => f.name), rows, numRows: n,
      allRows: () => cells(table, fields, kinds, Infinity) };
  }

  layout();
  select(location.hash.slice(1), true);
})();
