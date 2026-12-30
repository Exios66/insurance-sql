"""Build the published report, docs/index.html (the reserving case), docs/pricing.html
(the pricing case), docs/ledger.html (SQL patterns on a synthetic ledger),
docs/console.html (the SQL console) and docs/performance.html (chapter 13, query
performance), and docs/search-index.js, which their search reads, from the pipeline's outputs.

Inputs: results/results.json, results/backtest_by_triangle.csv, results/performance.json
(made by `make performance`, as its timings depend on the machine), the dbt model files
(shown verbatim, before dbt fills in ref() and var()), the casebook queries in casebook/
and the tables they read in docs/data/. Output: one HTML page with its CSS,
data and chart code inlined, the web fonts it loads (copied from report/fonts/ to docs/fonts/),
and docs/.nojekyll for GitHub Pages.

Every number on the page is a [[placeholder]] filled from those inputs. The narrative
guards below fail the build if the data stops supporting a sentence the page makes.
"""
from __future__ import annotations

import csv
import html
import json
import math
import pathlib
import re
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
ASSETS = ROOT / "report"
RESULTS = ROOT / "results"
OUT = ROOT / "docs" / "index.html"
PRICING_OUT = ROOT / "docs" / "pricing.html"
LEDGER_OUT = ROOT / "docs" / "ledger.html"
CONSOLE_OUT = ROOT / "docs" / "console.html"
SEARCH_OUT = ROOT / "docs" / "search-index.js"
CASEBOOK = ROOT / "casebook"
CONSOLE_DATA = ROOT / "docs" / "data"
FONTS = ASSETS / "fonts"
MODELS = ROOT / "dbt" / "models"
MACROS = ROOT / "dbt" / "macros"

AUTHOR = "Jack J. Burleson"
REPO = "https://github.com/Exios66/insurance-sql"
PAGES_URL = "https://exios66.github.io/insurance-sql/"
PORTFOLIO_URL = "https://exios66.github.io/resume/"


# ---------- formatting ----------
def pct(v: float, d: int = 0) -> str:
    return f"{100 * v:.{d}f}%"


def signed_pct(v: float, d: int = 1) -> str:
    s = f"{100 * v:+.{d}f}%"
    return s.replace("-", "−")


def thousands(v: float) -> str:
    return f"{v:,.0f}"


# ---------- SQL shown on the page ----------
SQL_KEYWORDS = {
    "select", "from", "where", "with", "as", "and", "or", "not", "join", "inner", "left", "on",
    "group", "by", "order", "having", "union", "all", "case", "when", "then", "else", "end",
    "over", "partition", "rows", "between", "unbounded", "preceding", "current", "row", "window",
    "desc", "asc", "is", "null", "distinct", "filter", "limit", "true", "false", "in", "rollup",
    "create", "replace", "macro", "or", "cast", "integer", "double", "varchar", "boolean",
}
TOKEN = re.compile(
    r"(?P<j>\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\})"
    r"|(?P<c>--[^\n]*)"
    r"|(?P<s>'(?:[^']|'')*')"
    r"|(?P<n>\b\d+(?:\.\d+)?\b)"
    r"|(?P<w>\b[A-Za-z_][A-Za-z0-9_]*\b)",
    re.S,
)


def highlight(sql: str) -> str:
    out, pos = [], 0
    for m in TOKEN.finditer(sql):
        out.append(html.escape(sql[pos:m.start()]))
        kind, tok = m.lastgroup, m.group()
        if kind == "w":
            cls = "tok-k" if tok.lower() in SQL_KEYWORDS else None
        else:
            cls = {"j": "tok-j", "c": "tok-c", "s": "tok-s", "n": "tok-n"}[kind]
        out.append(f'<span class="{cls}">{html.escape(tok)}</span>' if cls else html.escape(tok))
        pos = m.end()
    out.append(html.escape(sql[pos:]))
    return "".join(out)


def macro_source(rel: str, name: str) -> str:
    """One macro of a dbt macro file, from its opening tag to its closing tag."""
    text = (MACROS / rel).read_text()
    m = re.search(r"\{% macro " + re.escape(name) + r"\(.*?\{% endmacro %\}", text, re.S)
    return m.group(0)


MACRO_CALLERS = {
    "chain_ladder.sql": "paid and reported-incurred models call it",
    "lorenz.sql": "the Gini and Lorenz models both call it",
}


def sql_block(title: str, note: str, files: list[str], console: str | None = None) -> str:
    """SQL shown verbatim. A file is a model path under dbt/models, or
    "macros/<file>#<macro>" for one macro of a file under dbt/macros. `console` names the
    casebook query (its file stem) that runs the same pattern in the SQL console."""
    parts = [f'<details class="sql"><summary>{title}</summary>',
             f'<p class="sql-note">{note}</p>']
    if console:
        if not (CASEBOOK / f"{console}.sql").exists():
            raise FileNotFoundError(f"casebook/{console}.sql")
        parts.append(f'<p class="sql-note"><a class="run-link" href="console.html#{console}">'
                     'Run a standalone version in your browser</a>, in the SQL console</p>')
    for rel in files:
        if rel.startswith("macros/"):
            file, name = rel.removeprefix("macros/").split("#")
            code = macro_source(file, name)
            parts.append(f'<p class="sql-note"><a href="{REPO}/blob/main/dbt/macros/{file}"><code>{name}</code></a>, '
                         f'a macro in <code>{file}</code>, as written: {MACRO_CALLERS[file]}, and dbt '
                         'fills in its arguments before DuckDB runs it</p>')
        else:
            code = (MODELS / rel).read_text().rstrip()
            parts.append(f'<p class="sql-note"><a href="{REPO}/blob/main/dbt/models/{rel}"><code>{pathlib.Path(rel).name}</code></a>, '
                         'as written: dbt fills in each <code>ref()</code> and <code>var()</code> before DuckDB runs it</p>')
        parts.append(f'<pre class="code"><code>{highlight(code)}</code></pre>')
    parts.append("</details>")
    return "\n".join(parts)


# ---------- the three cases and the console, one switcher on every page ----------
CASES = [
    ("index.html", "Reserving backtest", "Real Schedule P filings"),
    ("pricing.html", "Motor pricing", "Real French motor policies"),
    ("ledger.html", "SQL patterns", '<em class="synth">Synthetic</em> claims ledger'),
]
TABS = CASES + [("console.html", "SQL console", "Runs in your browser"),
                ("performance.html", "Query performance", "Chapter 13, timed")]


CURRENT_PAGE = ' aria-current="page"'
TAB_RULE = '<i class="tab-rule"></i>'


def cases_nav(current: str) -> str:
    """The switcher at the top of each page: a tab for each case and one for the console,
    the current one ruled off."""
    tabs = "".join(
        f'<a href="{href}"{CURRENT_PAGE if href == current else ""}><b>{name}</b><span>{data}</span>'
        f'{TAB_RULE if href == current else ""}</a>'
        for href, name, data in TABS)
    return f'<nav class="cases" aria-label="The three cases, the SQL console and query performance">{tabs}</nav>'


# ---------- the quick menu: a button that follows the reader down the page ----------
ICONS = {   # drawn on a 24-unit grid; shapes follow Lucide (ISC licence), as the portfolio's do
    "top": '<path d="m5 11 7-7 7 7"/><path d="M12 20V4"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m21 21-5-5"/>',
    "next": '<path d="M4 12h16"/><path d="m13 5 7 7-7 7"/>',
    "console": '<path d="m5 8 4 4-4 4"/><path d="M12 17h7"/>',
    "code": '<path d="m16 18 6-6-6-6"/><path d="m8 6-6 6 6 6"/>',
    "portfolio": '<path d="M12 7v13"/><path d="M3 18V4h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5v14h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"/>',
}


def quick_menu(current: str) -> str:
    """The menu at the bottom right. Its next page follows the order of the tabs, and the
    console is left out where it is the current or the next page. Shown by ui.js."""
    pages = [href for href, _, _ in TABS]
    following = TABS[(pages.index(current) + 1) % len(TABS)]
    links = [("portfolio", f"{PORTFOLIO_URL}projects/loss-ledger.html", "Case study on the portfolio"),
             ("code", REPO, "Code on GitHub")]
    if "console.html" not in (current, following[0]):
        links.append(("console", "console.html", "SQL console"))
    links.append(("next", following[0], f"Next: {following[1]}"))

    def icon(name: str) -> str:
        return f'<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">{ICONS[name]}</svg>'

    rows = [f'<li><a href="{href}">{label}{icon(name)}</a></li>' for name, href, label in links]
    rows.append(f'<li><button type="button" id="quick-search">Search{icon("search")}</button></li>')
    rows.append(f'<li><a href="#top" id="quick-top">Back to top{icon("top")}</a></li>')
    return (f'<nav class="quick" id="quick" aria-label="Quick menu" hidden>'
            f'<ul id="quick-list" hidden>{"".join(rows)}</ul>'
            '<button class="quick-toggle" id="quick-toggle" type="button" aria-label="Quick menu" aria-expanded="false" '
            'aria-controls="quick-list"><svg class="icon" viewBox="0 0 24 24" aria-hidden="true">'
            '<path class="r1" d="M4 6h16"/><path class="r2" d="M4 12h16"/><path class="r3" d="M4 18h16"/></svg></button></nav>')


# ---------- search: every heading, chart, term, query and table on the five pages ----------
def plain(fragment: str) -> str:
    """The words of a piece of HTML."""
    fragment = re.sub(r'<span class="num">.*?</span>', "", fragment)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


def snippet(text: str, limit: int = 150) -> str:
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.(") + "…"


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def add_anchors(page: str) -> str:
    """Give each chart and glossary term an id, so a search result can open at it. A chart is
    named by its function, since its caption holds numbers that change."""
    def figure(m: re.Match) -> str:
        source = re.search(r'data-source="([^"]+)"', m[2])
        name = re.search(r'data-chart="([^"]+)"', m[2])[1] + (f"-{source[1]}" if source else "")
        return f'<figure{m[1]} id="fig-{slug(name)}">{m[2]}</figure>'

    page = re.sub(r"<figure((?:(?! id=)[^>])*)>(.*?)</figure>", figure, page, flags=re.S)
    return re.sub(r"<dt>(.*?)</dt>", lambda m: f'<dt id="term-{slug(plain(m[1]))}">{m[1]}</dt>', page)


def search_index(pages: dict[str, str]) -> list[dict]:
    """One entry per place a reader might look for, read from the built pages themselves, so
    the index cannot name a section or quote a number the pages do not show."""
    entries = [{"kind": "Page", "title": name, "page": name, "url": href, "text": plain(data)}
               for href, name, data in TABS]
    for href, name, _ in TABS:
        page = pages[href]

        def add(kind: str, title: str, anchor: str, text: str) -> None:
            entries.append({"kind": kind, "title": plain(title), "page": name, "url": f"{href}#{anchor}",
                            "text": snippet(plain(text))})

        for m in re.finditer(r'<h([23])[^>]* id="([^"]+)"[^>]*>(.*?)</h\1>(.*?)(?=<h[23]|</main>)', page, re.S):
            if m[2] == "query-title":   # the console's open query; every query is listed below
                continue
            para = re.search(r"<(p|li)\b(?![^>]*chips-h)[^>]*>(.*?)</\1>", m[4], re.S)
            add("Section", m[3], m[2], para[2] if para else "")
        for m in re.finditer(r'<figure[^>]* id="([^"]+)"[^>]*>.*?<figcaption>\s*<b>(.*?)</b>(.*?)</figcaption>', page, re.S):
            add("Chart", m[2], m[1], m[3])
        for m in re.finditer(r'<dt id="([^"]+)">(.*?)</dt><dd>(.*?)</dd>', page, re.S):
            add("Term", m[2], m[1], m[3])
        if href == "console.html":
            for q in casebook():
                add("Query", html.escape(q["title"]), q["stem"], f'Chapter {q["chapter"]}, reads {", ".join(q["reads"])}')
            for m in re.finditer(r'<tr><td><a href="data/[^"]+" download><code>(.*?)</code></a></td><td>(.*?)</td>', page, re.S):
                add("Table", m[1], "tables", m[2])
    return entries


def render_search_index(pages: dict[str, str] | None = None) -> str:
    """docs/search-index.js, loaded when a reader first reaches for the search."""
    pages = pages or {"index.html": render(), "pricing.html": render_pricing(), "ledger.html": render_ledger(),
                      "console.html": render_console(), "performance.html": render_performance()}
    rows = ",\n".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) for e in search_index(pages))
    return f"window.LEDGER_INDEX = [\n{rows}\n];\n"


# ---------- context ----------
def load() -> tuple[dict, list[dict]]:
    res = json.loads((RESULTS / "results.json").read_text())
    with (RESULTS / "backtest_by_triangle.csv").open(newline="") as f:
        books = list(csv.DictReader(f))
    return res, books


def odp_golden_book_count() -> int:
    """How many CAS books the bootstrap golden test compares draw for draw."""
    src = (ROOT / "tests" / "test_odp_bootstrap.py").read_text()
    return int(re.search(r"^SAMPLE_SIZE = (\d+)", src, re.M).group(1))


def golden_book_count() -> int:
    src = (ROOT / "tests" / "test_cas_triangles_match_chainladder.py").read_text()
    return int(re.search(r"^SAMPLE_SIZE = (\d+)", src, re.M).group(1))


METHOD_NAMES = {
    "paid_cl_mack": "Mack (lognormal)",
    "paid_cl_odp": "Chain-ladder bootstrap",
    "paid_cl_odp_shifted": "Bootstrap, centred",
    "paid_bf_odp": "Bornhuetter–Ferguson",
    "paid_bf_odp_line_lr": "BF, one line ratio",
    "paid_cc_odp": "Cape Cod",
    "paid_cc_odp_decay1": "Cape Cod, no decay",
}
POINT_NAMES = {"paid_cl": "Paid chain-ladder", "paid_bf": "Bornhuetter–Ferguson",
               "paid_cc": "Cape Cod", "carried": "Carried by the insurer"}


def methods_golden_counts() -> tuple[int, int]:
    """Books compared with chainladder, and books compared draw for draw, in test_methods.py."""
    src = (ROOT / "tests" / "test_methods.py").read_text()
    return (int(re.search(r"^SAMPLE_SIZE = (\d+)", src, re.M).group(1)),
            int(re.search(r"^DRAW_SAMPLE_SIZE = (\d+)", src, re.M).group(1)))


def check(condition: bool, sentence: str) -> None:
    if not condition:
        raise AssertionError(f"narrative guard failed, the page would claim: {sentence}")


def context(res: dict) -> dict:
    lob = {r["lob"]: r for r in res["backtest_by_lob"]}
    total = lob["all"]
    funnel = {r["step"]: r["triangles"] for r in res["quality_funnel"]}
    width = {r["width_quartile"]: r for r in res["by_interval_width"]}
    ex1, ex2 = res["example_triangles"]

    # ex2's slower development: the run of ages, from the first, where realized < estimated
    slow = []
    for f in ex2["factors"]:
        if f["realized_factor"] is not None and f["realized_factor"] < f["dev_factor"]:
            slow.append(f["from_lag"])
        else:
            break

    unc = res["uncertainty"]
    sens = {r["check_order"]: r for r in res["sensitivity"]}

    def cell_counts(book: dict) -> tuple[int, int, int]:
        """Projected future cells: how many there were, and how many ran high and low."""
        future = [c for c in book["cells"] if not c["is_known"]]
        high = sum(c["projected_paid"] > c["actual_paid"] for c in future)
        low = sum(c["projected_paid"] < c["actual_paid"] for c in future)
        return len(future), high, low

    ex1_n, _, ex1_low = cell_counts(ex1)
    ex2_n, ex2_high, _ = cell_counts(ex2)
    q = [width[k]["coverage_95"] for k in (1, 2, 3, 4)]

    # narrative guards: each mirrors a sentence on the page
    lines = [k for k in lob if k != "all"]
    check(all(lob[k]["coverage_95"] < 0.95 and lob[k]["coverage_50"] < 0.50 for k in lines),
          "no line reaches its promised coverage")
    check(unc["coverage_95_ci"][1] < 0.90 and unc["coverage_50_ci"][1] < 0.45,
          "even the top of the confidence interval is far below the promise")
    check(abs(total["share_above_95"] - total["share_below_95"]) < 0.03,
          "pooled, about as many misses fell above as below")
    check(abs(total["median_error_pct_of_reserve"]) < 0.03, "pooled, the median estimate was close")
    check(lob["comauto"]["median_error_pct_of_reserve"] < 0 < lob["ppauto"]["median_error_pct_of_reserve"],
          "commercial auto fell short and private passenger auto ran over")
    check(q[0] < unc["rest_coverage_95"] and unc["q1_minus_rest_ci"][1] < 0,
          "the narrowest quarter covered less than the rest, beyond resampling noise")
    check(q[0] == min(q), "the narrowest quarter covered least")
    check(not all(a <= b for a, b in zip(q, q[1:])), "there is no steady gradient across quarters")
    check(lob["ppauto"]["share_below_95"] > lob["ppauto"]["share_above_95"],
          "private passenger auto misses fell mostly below")
    check(all(lob[k]["share_above_95"] > lob[k]["share_below_95"] for k in ("comauto", "othliab", "wkcomp")),
          "commercial auto, other liability and workers' comp misses fell mostly above")
    check(all(r["coverage_95"] < 0.85 and r["coverage_50"] < 0.40 for r in res["sensitivity"]),
          "no subset or interval shape comes close to the promise")
    check(sens[1]["triangles"] == total["triangles"] and sens[1]["coverage_95"] == total["coverage_95"],
          "the first sensitivity row is the headline")
    check(sens[5]["coverage_95"] > sens[1]["coverage_95"], "a normal interval covers a little more")
    check(ex1["reserve_p02_5"] <= ex1["actual_reserve"] <= ex1["reserve_p97_5"],
          f"{ex1['company_name']}'s outcome fell inside its interval")
    check(ex2["actual_reserve"] < ex2["reserve_p02_5"], f"{ex2['company_name']}'s outcome fell below its interval")
    check(ex1["lob"] == ex2["lob"] == "ppauto", "both worked examples are private passenger auto")
    check(len(slow) >= 2 and slow[0] == 1, f"{ex2['company_name']} developed more slowly from the first age")
    check(ex2_high >= 0.9 * ex2_n, f"nearly all of {ex2['company_name']}'s projections ran high")
    check(ex1_low > ex1_n / 2, f"{ex1['company_name']} developed faster than its history")

    # chapter 9: the pre-registered comparison of Mack's interval with the ODP bootstrap
    meth = {(m["method"], m["replicate"]): m for m in res["methods"]}
    mack, odp = meth[("paid_cl_mack", 1)], meth[("paid_cl_odp", 1)]
    shifted = meth[("paid_cl_odp_shifted", 1)]
    mc = res["method_comparison"]
    boot = res["bootstrap"]
    check(mack["coverage_95"] == total["coverage_95"] and mack["triangles"] == total["triangles"],
          "the comparison's Mack row is the headline")
    check(mc["wording"] == "not distinguishable" and mc["monte_carlo"]["wording_replicate_2"] == mc["wording"],
          "by the pre-registered rule the two intervals are not distinguishable, in both replicates")
    check(mc["d"]["value"] < 0 and mc["d_without_top"]["ci"][0] < 0 < mc["d_without_top"]["ci"][1],
          "the average leans to Mack, and without five books it sits on zero")
    check(odp["coverage_95"] > mack["coverage_95"] and mc["coverage_95_difference"]["ci"][0] > 0,
          "the bootstrap covers more, beyond resampling noise")
    check(odp["coverage_95"] < 0.85 and odp["coverage_50"] < 0.40 and shifted["coverage_95"] < 0.85,
          "the bootstrap is still far from its promise, centred or not")
    check(odp["mean_interval_score_95"] > mack["mean_interval_score_95"],
          "the bootstrap's mean interval score is higher (worse)")
    check(mack["ran_out_covered_95"] == 0 < odp["ran_out_covered_95"] < odp["ran_out"],
          "the bootstrap covers some, not all, of the books whose reserve ran out")
    check(mc["share_odp_better"]["value"] < 0.5, "the bootstrap scored better on fewer than half the books")
    check(abs(shifted["coverage_95"] - odp["coverage_95"]) < 0.01,
          "centring the draws leaves the bootstrap's 95% coverage where it was")
    check(abs(res["reference_odp"]["sd_reserve"] / 2_945_646 - 1) < 0.08,
          "on Taylor-Ashe the bootstrap's prediction error is within 8% of the analytic value")

    def num(x: float, d: int = 2) -> str:
        return f"{x:.{d}f}".replace("-", "\u2212")

    def ci(x: dict, d: int = 2) -> str:
        lo, hi = x["ci"]
        return f"{num(x['value'], d)} ({num(lo, d)} to {num(hi, d)})"

    # chapter 9, M3b: Bornhuetter-Ferguson and Cape Cod against the chain-ladder bootstrap
    ec = res["exploratory_contrasts"]
    e1, e2 = ec["contrasts"]["E1"], ec["contrasts"]["E2"]
    bf, cc = meth[("paid_bf_odp", 1)], meth[("paid_cc_odp", 1)]
    bf_line, cc1 = meth[("paid_bf_odp_line_lr", 1)], meth[("paid_cc_odp_decay1", 1)]
    sens_bf, sens_cc = ec["sensitivities"]["paid_bf_odp_line_lr"], ec["sensitivities"]["paid_cc_odp_decay1"]
    inc = res["incurred_scoreboard"]
    inc_ln, inc_norm = inc["intervals"]
    point = {(r["method"], r["lob"]): r for r in res["point_estimates"]}
    apr = {r["lob"]: r for r in res["apriori"]}
    check(e1["method"] == "paid_bf_odp" and e2["method"] == "paid_cc_odp" and ec["books"] == total["triangles"],
          "both contrasts are on the scored books")
    check(e1["wording"] == "mixed" and e1["monte_carlo"]["wording_replicate_2"] == "mixed",
          "by the pre-registered rule Bornhuetter-Ferguson is mixed, in both replicates")
    check(e1["d"]["value"] > 0 and e1["p_holm"] < 0.05 and e1["share_method_better"]["ci"][1] < 0.5,
          "Bornhuetter-Ferguson wins the average but loses on most books")
    check(e2["wording"] == "better" and e2["monte_carlo"]["wording_replicate_2"] == "better",
          "by the pre-registered rule Cape Cod is better, in both replicates")
    check(e2["d"]["value"] > 0 and 0.04 < e2["p_holm"] < 0.05 and e2["share_method_better"]["ci"][0] > 0.5,
          "Cape Cod scores better on most books, with an adjusted p-value just under 0.05")
    check(all(c["d_without_top"]["ci"][0] < 0 < c["d_without_top"]["ci"][1] for c in (e1, e2)),
          "without five books, neither average advantage is distinguishable from zero")
    check(e1["median_d"]["ci"][1] < 0 < e2["median_d"]["ci"][0],
          "on the typical book, the bootstrap beats Bornhuetter-Ferguson and Cape Cod beats the bootstrap")
    check(bf["coverage_95"] > odp["coverage_95"] and e1["coverage_95_difference"]["ci"][0] > 0,
          "Bornhuetter-Ferguson covers more than the chain-ladder bootstrap, beyond resampling noise")
    check(cc["coverage_95"] < odp["coverage_95"] and e2["coverage_95_difference"]["ci"][1] < 0,
          "Cape Cod covers less than the chain-ladder bootstrap, beyond resampling noise")
    main4 = [mack, odp, bf, cc]
    check(all(abs(bf[k] - n) == min(abs(m[k] - n) for m in main4) for k, n in (("coverage_95", 0.95), ("coverage_50", 0.5))),
          "Bornhuetter-Ferguson comes closest to the promise at both levels")
    check(bf["coverage_95"] < 0.95 and bf["coverage_50"] > 0.5,
          "Bornhuetter-Ferguson's 95% intervals still fall short, while its 50% intervals cover a little more than half")
    check(bf["mean_interval_score_95"] == min(m["mean_interval_score_95"] for m in main4),
          "Bornhuetter-Ferguson has the lowest mean interval score")
    check(cc["coverage_95"] < mack["coverage_95"], "Cape Cod covers less than even Mack's interval")
    check(sens_bf["share_method_better"]["ci"][1] < 0.5 and sens_bf["coverage_95_difference"]["ci"][0] > 0
          and sens_bf["d"]["ci"][0] > 0,
          "with one line loss ratio, Bornhuetter-Ferguson tells the same story")
    check(sens_cc["d"]["ci"][0] < 0 < sens_cc["d"]["ci"][1] and sens_cc["share_method_better"]["ci"][0] > 0.5
          and cc1["coverage_95"] < cc["coverage_95"],
          "without decay, Cape Cod's average advantage is not distinguishable from zero, it covers even less, "
          "and it still scores better on most books")
    check(apr["medmal"]["sigma_is_pooled"] and apr["prodliab"]["sigma_is_pooled"]
          and not any(apr[k]["sigma_is_pooled"] for k in ("comauto", "othliab", "ppauto", "wkcomp")),
          "medical malpractice and product liability use the pooled sigma, the other lines their own")
    check(point[("paid_bf", "all")]["median_error_pct_of_estimate"] < 0 < point[("paid_cc", "all")]["median_error_pct_of_estimate"],
          "Bornhuetter-Ferguson's median estimate fell short and Cape Cod's ran over")
    check(point[("carried", "all")]["share_over"] > 0.75
          and point[("carried", "all")]["share_over"] > max(point[(m, "all")]["share_over"] for m in ("paid_cl", "paid_bf", "paid_cc")),
          "the carried reserve ran over the tenth-year outcome on most books, more often than any method")
    check(inc_ln["share_below_95"] > inc_ln["share_above_95"] and inc["scored_actual_nonpositive"] > 0,
          "reported-incurred misses fell mostly below, some because reported incurred fell")
    check(inc_ln["coverage_95"] < 0.85 and inc_ln["coverage_50"] < 0.40 and inc_norm["coverage_95"] < 0.85,
          "reported-incurred chain-ladder is also far from its promise, with either shape")
    check(inc["scored"] + inc["nonpositive_reserve"] == inc["with_complete_outcome"] == inc_norm["triangles"]
          and inc["scored"] == inc_ln["triangles"],
          "the incurred book counts add up")
    n_methods_golden, n_methods_draw_books = methods_golden_counts()

    def contrast_row(label, c, m):
        lo, hi = c["share_method_better"]["ci"]
        d_lo, d_hi = c["d"]["ci"]
        d_cell = f"{num(c['d']['value'], 3)}<span class=\"cell-ci\">{num(d_lo, 3)} to {num(d_hi, 3)}</span>"
        return (f"<tr><td>{label} {METHOD_NAMES[c['method']]}</td><td class=\"num\">{pct(m['coverage_95'])}</td>"
                f"<td class=\"num\">{pct(m['coverage_50'])}</td>"
                f"<td class=\"num\">{d_cell}</td>"
                f"<td class=\"num\">{pct(c['share_method_better']['value'])}"
                f"<span class=\"cell-ci\">{100 * lo:.0f}–{pct(hi)}</span></td>"
                f"<td class=\"num\">{c['p_holm']:.3f}</td><td>{c['wording'].capitalize()}</td></tr>")

    contrast_table = (
        '<div class="table-scroll" tabindex="0" role="region" aria-label="Pre-registered contrasts with the chain-ladder bootstrap">'
        '<table class="metrics wrap-cells"><thead><tr><th scope="col">Against the chain-ladder bootstrap</th>'
        '<th scope="col" class="num">In 95% interval</th><th scope="col" class="num">In 50% interval</th>'
        '<th scope="col" class="num">Score difference D (95% CI)</th><th scope="col" class="num">Scored better on</th>'
        '<th scope="col" class="num">Holm-adjusted p</th><th scope="col">Pre-registered wording</th></tr></thead><tbody>\n'
        + contrast_row("E1", e1, bf) + "\n" + contrast_row("E2", e2, cc)
        + "\n</tbody></table></div>")
    point_rows = "\n".join(
        f"<tr><td>{POINT_NAMES[m]}</td><td class=\"num\">{signed_pct(point[(m, 'all')]['median_error_pct_of_estimate'])}</td>"
        f"<td class=\"num\">{pct(point[(m, 'all')]['share_over'])}</td>"
        f"<td class=\"num\">{signed_pct(point[(m, 'all')]['median_error_pct_of_premium'])}</td></tr>"
        for m in ("paid_cl", "paid_bf", "paid_cc", "carried"))
    point_table = (
        '<div class="table-scroll" tabindex="0" role="region" aria-label="Point estimates against the paid outcome">'
        '<table class="metrics wrap-cells"><thead><tr><th scope="col">Estimate</th><th scope="col" class="num">Median error, % of the estimate</th>'
        '<th scope="col" class="num">Ran over</th><th scope="col" class="num">Median error, % of premium</th></tr></thead>'
        f"<tbody>\n{point_rows}\n</tbody></table></div>")


    sens_rows = "\n".join(
        f"<tr><td>{html.escape(r['subset'])}</td><td class=\"num\">{r['triangles']}</td>"
        f"<td class=\"num\">{pct(r['coverage_95'])}</td><td class=\"num\">{pct(r['coverage_50'])}</td></tr>"
        for r in res["sensitivity"])
    sensitivity_table = (
        '<div class="table-scroll" tabindex="0" role="region" aria-label="Sensitivity of coverage to the subset of books">'
        '<table class="metrics"><thead><tr><th scope="col">Books</th><th scope="col" class="num">Count</th>'
        '<th scope="col" class="num">In 95% interval</th><th scope="col" class="num">In 50% interval</th></tr></thead>'
        f"<tbody>\n{sens_rows}\n</tbody></table></div>")

    f1 = ex2["factors"][0]
    tests = res["dbt_tests"]
    return {
        "author": AUTHOR, "repo": REPO, "pages_url": PAGES_URL, "portfolio_url": PORTFOLIO_URL,
        "valuation_year": res["valuation_year"],
        "n_total": funnel[1], "n_scored": total["triangles"],
        "cov95": pct(total["coverage_95"]), "cov50": pct(total["coverage_50"]),
        # the hero's shortfall, in points, from the rounded figures it sits under
        "short95": 95 - round(100 * total["coverage_95"]),
        "short50": 50 - round(100 * total["coverage_50"]),
        "above95": pct(total["share_above_95"]), "below95": pct(total["share_below_95"]),
        "med_err_res": signed_pct(total["median_error_pct_of_reserve"]),
        "comauto_err": pct(abs(lob["comauto"]["median_error_pct_of_reserve"]), 1),
        "ppauto_err": pct(abs(lob["ppauto"]["median_error_pct_of_reserve"]), 1),
        # lower ends without a % sign, so a range reads "71–80%"
        "cov95_lo": f"{100 * unc['coverage_95_ci'][0]:.0f}", "cov95_hi": pct(unc["coverage_95_ci"][1]),
        "cov50_lo": f"{100 * unc['coverage_50_ci'][0]:.0f}", "cov50_hi": pct(unc["coverage_50_ci"][1]),
        "n_companies": unc["companies"], "rest_cov95": pct(unc["rest_coverage_95"]),
        "gap_lo": f"{100 * abs(unc['q1_minus_rest_ci'][1]):.0f}",
        "gap_hi": f"{100 * abs(unc['q1_minus_rest_ci'][0]):.0f}",
        "n_premium_only": sens[6]["triangles"] - sens[1]["triangles"],
        "n_nonpos": sens[1]["triangles"] - sens[4]["triangles"],
        "ex1_cells_future": ex1_n, "ex1_cells_low": ex1_low,
        "ex2_cells_future": ex2_n, "ex2_cells_high": ex2_high,
        "q1_cov95": pct(width[1]["coverage_95"]), "q2_cov95": pct(width[2]["coverage_95"]),
        "q3_cov95": pct(width[3]["coverage_95"]), "q4_cov95": pct(width[4]["coverage_95"]),
        "q1_max_cv": pct(width[1]["max_mack_cv"]),
        "pit_expected": f"{total['triangles'] / 10:.0f}",
        "genins_ultimate": thousands(res["reference_mack_1993"]["ultimate"]),
        "genins_se": thousands(res["reference_mack_1993"]["mack_se"]),
        "n_golden_books": golden_book_count(),
        "n_dbt_tests": tests["data_tests"] + tests["unit_tests"],
        "ex1_name": html.escape(ex1["company_name"]), "ex2_name": html.escape(ex2["company_name"]),
        "ex1_est": thousands(ex1["estimated_reserve"]), "ex1_act": thousands(ex1["actual_reserve"]),
        "ex1_lo": thousands(ex1["reserve_p02_5"]), "ex1_hi": thousands(ex1["reserve_p97_5"]),
        "ex2_est": thousands(ex2["estimated_reserve"]), "ex2_act": thousands(ex2["actual_reserve"]),
        "ex2_lo": thousands(ex2["reserve_p02_5"]), "ex2_hi": thousands(ex2["reserve_p97_5"]),
        "ex2_slow_from": slow[0], "ex2_slow_to": slow[-1],
        "ex2_f1_est": f"{f1['dev_factor']:.3f}", "ex2_f1_real": f"{f1['realized_factor']:.3f}",
        "ppauto_below": pct(lob["ppauto"]["share_below_95"]), "ppauto_above": pct(lob["ppauto"]["share_above_95"]),
        "medmal_n": lob["medmal"]["triangles"], "prodliab_n": lob["prodliab"]["triangles"],
        "sensitivity_table": sensitivity_table,
        "odp_cov95": pct(odp["coverage_95"]), "odp_cov50": pct(odp["coverage_50"]),
        "odp_shifted_cov95": pct(shifted["coverage_95"]),
        "cov_diff": f"{100 * mc['coverage_95_difference']['value']:.1f}",
        "cov_diff_lo": f"{100 * mc['coverage_95_difference']['ci'][0]:.1f}",
        "cov_diff_hi": f"{100 * mc['coverage_95_difference']['ci'][1]:.1f}",
        "is_mack": f"{mack['mean_interval_score_95']:.2f}", "is_odp": f"{odp['mean_interval_score_95']:.2f}",
        "d_primary": ci(mc["d"]),
        "d_without_top": ci(mc["d_without_top"], 3), "n_top": mc["d_without_top"]["books_removed"],
        "share_better": pct(mc["share_odp_better"]["value"]),
        "share_better_lo": f"{100 * mc['share_odp_better']['ci'][0]:.0f}",
        "share_better_hi": pct(mc["share_odp_better"]["ci"][1]),
        "d_rep2": f"{mc['monte_carlo']['d_replicate_2']:.2f}".replace("-", "\u2212"),
        "d_shifted": ci(mc["d_mean_shifted"]),
        "d_per_reserve": ci(mc["d_per_reserve"]),
        "n_clean_books": mc["d_no_degenerate_draws"]["books"],
        "d_clean": ci(mc["d_no_degenerate_draws"], 3),
        "ran_out_odp": odp["ran_out_covered_95"], "n_ran_out": odp["ran_out"],
        "boot_draws_per_book": f"{boot['kept_draws'] // boot['books']:,}",
        "n_odp_golden_books": odp_golden_book_count(),
        "boot_books": boot["books"], "boot_degenerate_books": boot["books_with_degenerate_draws"],
        "boot_max_degenerate": pct(boot["max_degenerate_share"]),
        "genins_odp_pe": thousands(res["reference_odp"]["sd_reserve"]),
        "prereg_url": f"{REPO}/blob/main/preregistration/m3-method-comparison.md",
        "contrast_table": contrast_table, "point_table": point_table,
        "bf_cov95": pct(bf["coverage_95"]), "bf_cov50": pct(bf["coverage_50"]),
        "cc_cov95": pct(cc["coverage_95"]), "cc_cov50": pct(cc["coverage_50"]),
        "is_bf": f"{bf['mean_interval_score_95']:.2f}", "is_cc": f"{cc['mean_interval_score_95']:.2f}",
        "bf_cov_diff": f"{100 * e1['coverage_95_difference']['value']:.1f}",
        "bf_cov_diff_lo": f"{100 * e1['coverage_95_difference']['ci'][0]:.1f}",
        "bf_cov_diff_hi": f"{100 * e1['coverage_95_difference']['ci'][1]:.1f}",
        "cc_cov_diff": f"{100 * abs(e2['coverage_95_difference']['value']):.1f}",
        "cc_cov_diff_lo": f"{100 * abs(e2['coverage_95_difference']['ci'][1]):.1f}",
        "cc_cov_diff_hi": f"{100 * abs(e2['coverage_95_difference']['ci'][0]):.1f}",
        "bf_d": ci(e1["d"], 3), "cc_d": ci(e2["d"], 3),
        "bf_p_holm": f"{e1['p_holm']:.3f}", "cc_p_holm": f"{e2['p_holm']:.3f}",
        "bf_share": pct(e1["share_method_better"]["value"]),
        "bf_share_lo": f"{100 * e1['share_method_better']['ci'][0]:.0f}",
        "bf_share_hi": pct(e1["share_method_better"]["ci"][1]),
        "cc_share": pct(e2["share_method_better"]["value"]),
        "cc_share_lo": f"{100 * e2['share_method_better']['ci'][0]:.0f}",
        "cc_share_hi": pct(e2["share_method_better"]["ci"][1]),
        "bf_odp_share": pct(1 - e1["share_method_better"]["value"]),
        "bf_d_without_top": ci(e1["d_without_top"], 3), "cc_d_without_top": ci(e2["d_without_top"], 3),
        "bf_median_d": ci(e1["median_d"], 3), "cc_median_d": ci(e2["median_d"], 3),
        "bf_d_rep2": num(e1['monte_carlo']['d_replicate_2'], 3), "cc_d_rep2": num(e2['monte_carlo']['d_replicate_2'], 3),
        "bf_mc_gap": num(e1['monte_carlo']['abs_difference'], 3), "cc_mc_gap": num(e2['monte_carlo']['abs_difference'], 3),
        "bf_line_d": ci(sens_bf["d"]), "bf_line_share": pct(sens_bf["share_method_better"]["value"]),
        "bf_line_cov95": pct(bf_line["coverage_95"]),
        "cc1_d": ci(sens_cc["d"]), "cc1_share": pct(sens_cc["share_method_better"]["value"]),
        "cc1_cov95": pct(cc1["coverage_95"]),
        "sigma_ppauto": f"{apr['ppauto']['sigma']:.2f}", "sigma_othliab": f"{apr['othliab']['sigma']:.2f}",
        "sigma_pooled": f"{apr['medmal']['sigma']:.2f}",
        "bf_point_err": signed_pct(point[("paid_bf", "all")]["median_error_pct_of_estimate"]),
        "cc_point_err": signed_pct(point[("paid_cc", "all")]["median_error_pct_of_estimate"]),
        "bf_point_over": pct(point[("paid_bf", "all")]["share_over"]),
        "cc_point_over": pct(point[("paid_cc", "all")]["share_over"]),
        "cl_point_over": pct(point[("paid_cl", "all")]["share_over"]),
        "carried_over": pct(point[("carried", "all")]["share_over"]),
        "carried_err": signed_pct(point[("carried", "all")]["median_error_pct_of_estimate"]),
        "carried_nonpos": point[("carried", "all")]["nonpositive_estimates"],
        "inc_n_est": inc["with_incurred_estimate"], "inc_n_scored": inc["scored"],
        "inc_nonpos": inc["nonpositive_reserve"], "inc_n_normal": inc_norm["triangles"],
        "inc_cov95": pct(inc_ln["coverage_95"]), "inc_cov50": pct(inc_ln["coverage_50"]),
        "inc_below": pct(inc_ln["share_below_95"]), "inc_above": pct(inc_ln["share_above_95"]),
        "inc_ran_out": inc["scored_actual_nonpositive"],
        "inc_normal_cov95": pct(inc_norm["coverage_95"]), "inc_normal_cov50": pct(inc_norm["coverage_50"]),
        "inc_neg_bulk": inc["scored_with_negative_bulk"],
        "inc_pit_expected": f"{inc['scored'] / 10:.0f}",
        "n_methods_golden": n_methods_golden, "n_methods_draw_books": n_methods_draw_books,
        "sql_methods": sql_block(
            "The dbt models: the a priori and the Bornhuetter–Ferguson and Cape Cod draws",
            "The a priori leaves the company out with a self-join and a median; the draws reuse the bootstrap's pseudo-triangles and add each method's own process variance.",
            ["marts/reserving/fct_reserve_apriori.sql", "marts/reserving/fct_method_reserve_draws.sql"],
            "09_bornhuetter_ferguson_and_cape_cod"),
        "sql_point": sql_block(
            "The dbt model: point estimates by line, with GROUPING SETS",
            "Each method's estimate becomes a row, and one GROUP BY gives every line and the total.",
            ["marts/reserving/mart_benchmark__point_estimates.sql"]),
        "sql_bootstrap": sql_block(
            "The dbt model: bootstrap pseudo-triangles",
            "Each known cell draws a residual with an MD5-keyed uniform, the pseudo-data are cumulated, and the factors are refitted, for every book, replicate and draw at once.",
            ["intermediate/int_bootstrap__draw_factors.sql"]),
        "data_sha_short": res["data_sha256"]["clrd2025"][:12],
        "sql_quality": sql_block(
            "The dbt model: data-quality rules",
            "Each rule is a boolean column, so the funnel above is a set of counts over this table.",
            ["intermediate/int_quality__triangle_rules.sql"], "01_which_data_can_we_trust"),
        "sql_factors": sql_block(
            "The dbt model: development factors and Mack's sigma",
            "Volume-weighted factors, the variance parameter for each age, Mack's extrapolation for the last one, and the cumulative factor to ultimate as a window product.",
            ["macros/chain_ladder.sql#chain_ladder_development_factors"], "07_chain_ladder_and_mack"),
        "sql_mack": sql_block(
            "The dbt model: reserves and Mack standard errors",
            "Per accident year, then per book with the covariance between years that share estimated factors.",
            ["macros/chain_ladder.sql#chain_ladder_reserve_by_accident_year",
             "macros/chain_ladder.sql#chain_ladder_reserve_totals"], "07_chain_ladder_and_mack"),
    }


def payload(res: dict, books: list[dict]) -> dict:
    lob_names = {r["lob"]: r["lob_name"] for r in res["backtest_by_lob"]}
    return {
        "funnel": res["quality_funnel"],
        "byLob": res["backtest_by_lob"],
        "pit": res["pit_deciles"],
        "width": res["by_interval_width"],
        "lobNames": lob_names,
        # one compact row per book: id, company, lob, estimate, actual, lo, hi, cv, pit,
        # and the warehouse's width rank, which orders the intervals chart
        "books": [
            [b["triangle_id"], b["company_name"], b["lob"],
             # exported precision: small books (an estimate of 1.35) must not round to whole units
             float(b["estimated_reserve"]), float(b["actual_reserve"]),
             float(b["reserve_p02_5"]), float(b["reserve_p97_5"]),
             round(float(b["mack_se"]) / float(b["estimated_reserve"]), 5), float(b["pit"]),
             int(b["width_rank"])]
            for b in books
        ],
        # replicate 1 only: replicate 2 exists to measure Monte Carlo error
        "methods": [m for m in res["methods"] if m["replicate"] == 1],
        "methodNames": METHOD_NAMES,
        "incurredPit": res["incurred_scoreboard"]["pit_deciles"],
        "examples": res["example_triangles"],
        "valuationYear": res["valuation_year"],
    }

# ---------- the pricing case (pricing.html) ----------
FACTOR_ORDER = ["bonus_malus", "driver_age", "vehicle_age", "area", "vehicle_brand", "vehicle_power", "fuel"]
FACTOR_LABELS = {
    "area": "Area (A rural to F urban)", "vehicle_power": "Vehicle power", "vehicle_age": "Vehicle age",
    "driver_age": "Driver age", "bonus_malus": "Bonus-malus level", "vehicle_brand": "Vehicle brand",
    "fuel": "Fuel", "region": "Region",
}
PLAN_LABELS = {"minimum_bias": "All seven factors (minimum bias)", "flat": "Flat rate (control)",
               **{f"one_way:{f}": f"{label} alone" for f, label in FACTOR_LABELS.items()}}


SCROLL_HINT = '<p class="scroll-hint" hidden>Scroll the table sideways to see every column.</p>'


def times(v: float, d: int = 2) -> str:
    return f"×{v:.{d}f}"


def pricing_context(res: dict) -> dict:
    p = res["pricing"]
    ing, amounts = p["ingest"], p["claim_amounts"]
    gini = {g["plan"]: g for g in p["gini"]}
    mb, bm, flat = gini["minimum_bias"], gini["one_way:bonus_malus"], gini["flat"]
    one_way = {(r["factor"], r["level"]): r for r in p["one_way"]}
    rel = {(r["factor"], r["level"]): r for r in p["relativities"]}
    cred = p["credibility"]
    regions = cred["regions_by_exposure"]
    small, large = regions[0], regions[-1]
    check_rows = {r["predictor"]: r for r in cred["holdout_check"]}
    young = one_way[("driver_age", "18–20")]
    forties = one_way[("driver_age", "41–50")]
    worst_bm = rel[("bonus_malus", "101+")]
    best_one_way = max((g for g in p["gini"] if g["factor"]), key=lambda g: g["gini"])

    # narrative guards: the page's sentences must stay true
    check(mb["gini"] > bm["gini"] and best_one_way["plan"] == "one_way:bonus_malus",
          "the seven factors rank better than the best single factor, which is bonus-malus")
    check(flat["gini"] == 0, "the flat plan scores exactly 0")
    check(min(gini.values(), key=lambda g: g["poisson_deviance"])["plan"] == "minimum_bias",
          "the seven-factor plan has the lowest Poisson deviance")
    check(all(g["predicted_claims"] > g["claims"] for g in p["gini"]),
          "all plans predicted more hold-out claims than happened")
    check(check_rows["credibility"]["poisson_deviance"] < check_rows["own_region"]["poisson_deviance"]
          < check_rows["collective"]["poisson_deviance"],
          "credibility beat the regions' own frequency, which beat one frequency for all")
    check(check_rows["own_region"]["poisson_deviance"] - check_rows["credibility"]["poisson_deviance"]
          < 0.2 * check_rows["own_region"]["poisson_deviance"], "credibility beat the regions' own only narrowly")
    check(young["frequency"] > 2 * forties["frequency"], "young drivers claim more than twice as often")
    check(rel[("driver_age", "18–20")]["one_way_relativity"] > 1.5 * rel[("driver_age", "18–20")]["relativity"],
          "one-way overstates young drivers")
    check(rel[("vehicle_brand", "B12")]["one_way_relativity"] > rel[("vehicle_brand", "B12")]["relativity"],
          "brand B12 falls once the other factors are fitted")
    check(worst_bm["relativity"] > worst_bm["one_way_relativity"], "bonus-malus's worst band grows")
    check(young["large_claim_share"] > 0.5, "most of the youngest drivers' claim amount is in large claims")
    check(amounts["amounts"] == one_way[("all", "All policies")]["claim_amounts"],
          "the amounts described are the ones that match a policy, as in the models")
    medians = [one_way[("driver_age", lvl)]["median_severity"] for lvl in
               [r["level"] for r in p["relativities"] if r["factor"] == "driver_age"]]
    check(max(medians) / min(medians) < 1.1, "the median claim barely moves between driver-age bands")

    def driver_row(r):
        return (f'<tr><td>{r["level"]}</td><td>{thousands(r["exposure"])}</td><td>{thousands(r["claims"])}</td>'
                f'<td>{r["frequency"]:.3f}</td><td>{thousands(r["claim_amounts"])}</td>'
                f'<td>{thousands(r["mean_severity"])}</td><td>{thousands(r["median_severity"])}</td>'
                f'<td>{pct(r["large_claim_share"])}</td></tr>')
    ages = sorted((r for r in p["one_way"] if r["factor"] == "driver_age"), key=lambda r: r["level_order"])
    driver_table = (
        '<p class="table-title">Frequency and severity by driver age, all policies. Severity in euros, over the '
        'claim amounts that match a policy</p>' + SCROLL_HINT +
        '<div class="table-scroll" tabindex="0" role="region" aria-label="Frequency and severity by driver age">'
        '<table class="metrics">'
        '<thead><tr><th scope="col">Driver age</th><th scope="col">Car-years</th><th scope="col">Claims</th><th scope="col">Frequency</th><th scope="col">Claim amounts</th>'
        '<th scope="col">Mean</th><th scope="col">Median</th><th scope="col">Share of amount in claims ≥ 100,000</th></tr></thead><tbody>'
        + "".join(driver_row(r) for r in ages) + "</tbody></table></div>")
    gini_rows = "".join(
        f'<tr><td>{PLAN_LABELS[g["plan"]]}</td><td>{g["gini"]:.3f}</td><td>{thousands(g["poisson_deviance"])}</td>'
        f'<td>{thousands(g["predicted_claims"])}</td></tr>' for g in p["gini"])
    gini_table = (
        f'<p class="table-title">Every plan on the hold-out: {thousands(mb["policies"])} policies, '
        f'{thousands(mb["claims"])} claims. Each one-factor plan prices with that factor\'s training frequencies</p>'
        + SCROLL_HINT +
        '<div class="table-scroll" tabindex="0" role="region" aria-label="Every plan on the hold-out">'
        '<table class="metrics">'
        '<thead><tr><th scope="col">Plan</th><th scope="col">Gini</th><th scope="col">Poisson deviance</th><th scope="col">Claims predicted</th></tr></thead><tbody>'
        + gini_rows + "</tbody></table></div>")
    top = p["top_claim_amounts"]
    sha = res["data_sha256"]
    return {
        "author": AUTHOR, "repo": REPO, "pages_url": PAGES_URL, "portfolio_url": PORTFOLIO_URL,
        "policies": thousands(ing["policies"]), "exposure": thousands(ing["exposure"]),
        "claims": thousands(ing["claims"]), "claim_amounts": thousands(ing["claim_amounts"]),
        "n_holdout": thousands(ing["holdout_policies"]), "holdout_claims": thousands(mb["claims"]),
        "gini_mb": f'{mb["gini"]:.3f}', "gini_bm": f'{bm["gini"]:.3f}', "gini_flat": f'{flat["gini"]:.3f}',
        "pred_mb": thousands(mb["predicted_claims"]), "pred_bm": thousands(bm["predicted_claims"]),
        "pred_flat": thousands(flat["predicted_claims"]),
        "glm_tol": "10<sup>−9</sup>" if p["glm_relative_difference_below"] == 1e-9 else str(p["glm_relative_difference_below"]),
        "n_exposure_capped": thousands(ing["policies_exposure_capped"]),
        "n_count_capped": thousands(ing["policies_claim_count_capped"]),
        "max_count": ing["max_claim_count_reported"],
        "n_no_amounts": thousands(ing["policies_with_claims_without_amounts"]),
        "n_orphans": thousands(ing["claim_amounts_without_policy"]),
        "overall_freq": f'{one_way[("all", "All policies")]["frequency"]:.3f}',
        "driver_table": driver_table,
        "young_freq": f'{young["frequency"]:.3f}',
        "young_ratio": f'{young["frequency"] / forties["frequency"]:.1f} times',
        "n_large": thousands(amounts["large_claims"]), "large_share": pct(amounts["large_claim_share"]),
        "young_large_share": pct(young["large_claim_share"]),
        "top_amounts": ", ".join(f'{t["claim_amount"]:,.2f}'.removesuffix(".00") for t in top),
        "top3_share": pct(amounts["top_three_amount_claims"] / amounts["amounts"]),
        "region_ratio": f'{large["exposure"] / small["exposure"]:.0f}',
        "small_exposure": thousands(small["exposure"]), "large_exposure": thousands(large["exposure"]),
        "k": thousands(cred["k"]), "small_z": f'{small["credibility"]:.2f}', "large_z": f'{large["credibility"]:.2f}',
        "n_regions": cred["regions"], "n_high_z": sum(r["credibility"] >= 0.75 for r in regions),
        "dev_cred": f'{check_rows["credibility"]["poisson_deviance"]:.1f}',
        "dev_own": f'{check_rows["own_region"]["poisson_deviance"]:.1f}',
        "dev_coll": f'{check_rows["collective"]["poisson_deviance"]:.1f}',
        "sweeps": p["bailey_sweeps"],
        "n_cells": thousands(p["n_rating_cells"]),
        "young_ow": times(rel[("driver_age", "18–20")]["one_way_relativity"]),
        "young_mb": times(rel[("driver_age", "18–20")]["relativity"]),
        "young_malus": pct(p["high_bonus_malus_share"]["drivers_18_20"]),
        "all_malus": pct(p["high_bonus_malus_share"]["all_policies"]),
        "b12_ow": times(rel[("vehicle_brand", "B12")]["one_way_relativity"]),
        "b12_mb": times(rel[("vehicle_brand", "B12")]["relativity"]),
        "bm_ow": times(worst_bm["one_way_relativity"]), "bm_mb": times(worst_bm["relativity"]),
        "gini_table": gini_table,
        "freq_sha_short": sha["freMTPL2freq"][:12], "sev_sha_short": sha["freMTPL2sev"][:12],
        "sql_one_way": sql_block(
            "Show the SQL: frequency and severity by factor",
            "Every factor and the total in one <code>GROUPING SETS</code> query; <code>FILTER</code> counts policies "
            "with a claim and the large-claim share; <code>nullif</code> keeps every ratio safe.",
            ["marts/pricing/mart_pricing__one_way.sql"], "03_frequency_and_severity_by_factor"),
        "sql_credibility": sql_block(
            "Show the SQL: Bühlmann–Straub credibility",
            "Within-region and between-region variance, the credibility weight and the credibility-weighted "
            "collective mean, all from the training policies.",
            ["marts/pricing/mart_pricing__region_credibility.sql"], "04_credibility_for_small_regions"),
        "sql_relativities": sql_block(
            "Show the SQL: minimum bias as a recursive CTE",
            "Each step of the recursion updates one factor from the current relativities of the others; "
            "the final step is normalised to each factor's base level.",
            ["marts/pricing/fct_pricing__relativities.sql"], "06_minimum_bias_relativities"),
        "sql_gini": sql_block(
            "Show the SQL: the Lorenz curve and the Gini",
            "Ties are grouped before the running sums, then the area under the curve is summed as trapezoids.",
            ["macros/lorenz.sql#lorenz_points", "marts/pricing/mart_pricing__gini.sql"], "05_gini_of_a_rating_plan"),
    }


def pricing_payload(res: dict) -> dict:
    p = res["pricing"]
    gini = {g["plan"]: g for g in p["gini"]}
    return {
        "relativities": p["relativities"],
        "factorOrder": FACTOR_ORDER,
        "factorLabels": FACTOR_LABELS,
        "credibility": p["credibility"],
        "lorenz": p["lorenz"],
        "lorenzPlans": [
            {"plan": "minimum_bias", "label": "All seven factors", "cls": "s1", "gini": gini["minimum_bias"]["gini"]},
            {"plan": "one_way:bonus_malus", "label": "Bonus-malus alone", "cls": "s3",
             "gini": gini["one_way:bonus_malus"]["gini"]},
        ],
    }


# ---------- the SQL patterns ledger (ledger.html), SYNTHETIC ----------
def long_date(iso: str) -> str:
    y, m, d = (int(x) for x in iso.split("-"))
    months = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
              "October", "November", "December"]
    return f"{d} {months[m - 1]} {y}"


def short_date(iso: str) -> str:
    return " ".join(long_date(iso).split()[:2])


def euros(v: float) -> str:
    return f"{v:,.2f}"


def power_of_ten_bound(log10_p: float) -> str:
    """p as an upper bound, "p < 10^-n", for a p too small to print (or to hold in a double)."""
    return f"p &lt; 10<sup>−{-math.ceil(log10_p)}</sup>"


def ledger_context(res: dict) -> dict:
    L = res["ledger"]
    P, n = L["parameters"], L["counts"]
    ex = L["example"]
    claim, versions, as_of = ex["claim"], ex["versions"], ex["as_of"]
    reopened = next(v for v in versions if v["change_reason"] == "reopened")
    closed_asof = next(r for r in as_of if r["status"] == "closed")
    final = as_of[-1]
    first_asof = as_of[0]
    summary = {r["episode_kind"]: r for r in L["reopen_summary"]}
    b_all, b_rest = L["benford"]["all amounts"], L["benford"]["without recurring amounts"]
    d1_all, d1_rest = b_all["digits"][0], b_rest["digits"][0]
    over = sorted((d for d in b_rest["digits"]), key=lambda d: d["observed_share"] - d["benford_share"])
    adj = L["adjuster_screen"]
    z_lo, z_hi = min(adj, key=lambda r: r["robust_z"]), max(adj, key=lambda r: r["robust_z"])
    years = L["exposure_by_year"]
    peak = max(L["as_of"], key=lambda r: r["claims_open"])
    recurring = L["recurring_amounts"]

    # narrative guards: the page's sentences must stay true
    check(reopened["valid_from"] > closed_asof["valuation_date"] > reopened_before(versions, reopened),
          "the example sat closed at a quarter end before it reopened")
    check(final["status"] == "closed" and final["case_reserve"] == 0, "the example ends closed with no reserve")
    check(abs(sum(y["earned_exposure"] for y in years) - L["total_exposure"]) < 1e-3,
          "the calendar years add back to the total exposure")
    check(d1_all["observed_share"] > 1.5 * d1_all["benford_share"] and b_all["log10_p_value"] < -10,
          "the real amounts do not follow Benford's law: far too many begin with 1")
    check(abs(d1_rest["observed_share"] - d1_rest["benford_share"]) < 0.01,
          "without the recurring amounts, 1 matches Benford's share within a point")
    check(b_rest["chi2"] > 100 and b_rest["log10_p_value"] < -10, "the misfit remains without them")
    check({over[-1]["digit"], over[-2]["digit"]} == {6, 7} and {d["digit"] for d in over[:3]} == {2, 3, 4},
          "6 and 7 are over-represented and 2 to 4 under")
    check(all(abs(r["robust_z"]) < 3.5 for r in adj), "no adjuster reaches the 3.5 flag")
    check(summary["reopened"]["median_days"] < summary["first open"]["median_days"],
          "reopened episodes are shorter than first ones")
    check(n["claims"] + n["amounts_without_policy"] == res["pricing"]["ingest"]["claim_amounts"],
          "every claim amount on a policy is in the ledger")
    check(L["as_of"][-1]["claims_open"] == 0 and L["as_of"][-1]["paid_to_date"] == n["total_amount"],
          "by the last quarter end every claim is closed and paid in full")

    def year_row(r):
        return (f'<tr><td>{r["calendar_year"]}</td><td>{thousands(r["policies_in_force"])}</td>'
                f'<td>{thousands(r["policies_wholly_in_year"])}</td><td>{r["earned_exposure"]:,.1f}</td></tr>')
    exposure_table = (
        '<p class="table-title">Earned exposure by calendar year. A term that crosses 31 December counts in both years, '
        'pro rata to its days</p>' + SCROLL_HINT +
        '<div class="table-scroll" tabindex="0" role="region" aria-label="Earned exposure by calendar year">'
        '<table class="metrics"><thead><tr><th scope="col">Calendar year</th><th scope="col">Policies in force</th><th scope="col">Wholly in the year</th>'
        '<th scope="col">Earned car-years</th></tr></thead><tbody>' + "".join(year_row(r) for r in years) +
        f'<tr class="total"><td>All years</td><td></td><td></td><td>{sum(r["earned_exposure"] for r in years):,.1f}</td></tr>'
        "</tbody></table></div>")
    version_rows = "".join(
        f'<tr><td>{v["version"]}</td><td>{v["status"]}</td><td>{v["adjuster_id"]}</td><td>{v["change_reason"]}</td>'
        f'<td>{v["valid_from"]}</td><td>{v["valid_to"] or "null (current)"}</td></tr>' for v in versions)
    versions_table = (
        f'<p class="table-title">Claim {claim["claim_id"]} in <code>dim_ledger__claim_status_scd2</code>: one row per '
        'version, each valid from its date up to, not including, the next</p>' + SCROLL_HINT +
        '<div class="table-scroll" tabindex="0" role="region" aria-label="The example claim\'s status history">'
        '<table class="metrics text-cells"><thead><tr><th scope="col">Version</th><th scope="col">Status</th><th scope="col">Adjuster</th><th scope="col">Change</th>'
        '<th scope="col">valid_from</th><th scope="col">valid_to</th></tr></thead><tbody>' + version_rows + "</tbody></table></div>")
    kinds = [("first open", "Open, first time"), ("closed before reopening", "Closed, then reopened"),
             ("reopened", "Open again after reopening")]
    reopen_table = (
        '<p class="table-title">Status episodes of every claim, from the gaps-and-islands query. Days</p>' + SCROLL_HINT +
        '<div class="table-scroll" tabindex="0" role="region" aria-label="Status episodes">'
        '<table class="metrics"><thead><tr><th scope="col">Episode</th><th scope="col">Episodes</th><th scope="col">Median</th><th scope="col">90th percentile</th>'
        '</tr></thead><tbody>' + "".join(
            f'<tr><td>{label}</td><td>{thousands(summary[k]["episodes"])}</td><td>{summary[k]["median_days"]:.0f}</td>'
            f'<td>{summary[k]["p90_days"]:.0f}</td></tr>' for k, label in kinds) + "</tbody></table></div>")
    generator_rows = [
        ("Policy terms", f'Each of the {thousands(n["policies"])} real policies starts on a day drawn uniformly from the '
                         f'{P["ledger_start_window_days"]} days after {long_date(P["ledger_first_start"])}, and runs for its '
                         'real exposure × 365 days.'),
        ("Accident and report", f'The accident falls uniformly in the term; the report follows after an exponential '
                                f'lag with a mean of {P["ledger_report_lag_days"]} days.'),
        ("Payments", f'One to {P["ledger_max_payments"]} payments, uniformly, splitting the real amount by random weights '
                     f'so that they add back to it to the cent, {P["ledger_payment_gap_days"]} days apart on average.'),
        ("Reopening", f'{pct(P["ledger_reopen_rate"])} of claims with two or more payments close early and reopen '
                      f'30 days plus an exponential wait (mean {P["ledger_reopen_gap_days"]} days) later.'),
        ("Adjusters", f'{P["ledger_adjusters"]} adjusters, one drawn at random per claim; '
                      f'{pct(P["ledger_reassign_rate"])} of claims are handed to another while first open.'),
        ("Case reserve", 'Set at report to the amount × a random factor from 0.5 to 1.5, and after each payment to what is '
                         'left × a factor from 0.7 to 1.3; zero when the claim closes, and set again when it reopens.'),
    ]
    generator_table = (
        '<div class="table-scroll" tabindex="0" role="region" aria-label="How the ledger is simulated">'
        '<table class="metrics wrap-cells"><thead><tr><th scope="col">Simulated</th><th scope="col">How</th></tr></thead><tbody>'
        + "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in generator_rows) + "</tbody></table></div>")
    return {
        "author": AUTHOR, "repo": REPO, "pages_url": PAGES_URL, "portfolio_url": PORTFOLIO_URL,
        "policies": thousands(n["policies"]), "claims": thousands(n["claims"]),
        "n_orphans": thousands(n["amounts_without_policy"]),
        "transactions": thousands(n["transactions"]), "payments": thousands(n["payments"]),
        "versions": thousands(n["status_versions"]), "total_amount": euros(n["total_amount"]),
        "n_reopened": thousands(n["reopened"]), "n_reassigned": thousands(n["reassigned"]),
        "mean_payments": f'{n["mean_payments"]:.1f}',
        "first_accident": long_date(n["first_accident"]), "last_accident": long_date(n["last_accident"]),
        "last_close": long_date(n["last_close"]),
        "seed": P["ledger_seed"],
        "generator_table": generator_table,
        "exposure_table": exposure_table, "total_exposure": f'{L["total_exposure"]:,.1f}',
        "n_years": len(years),
        "ex_id": claim["claim_id"], "ex_amount": euros(claim["claim_amount"]),
        "ex_report": long_date(claim["report_date"]), "ex_payments": claim["n_payments"],
        "ex_first_adj": claim["first_adjuster_id"], "ex_last_adj": claim["last_adjuster_id"],
        "versions_table": versions_table,
        "ex_reassigned": long_date(versions[1]["valid_from"]),
        "ex_reopened": long_date(reopened["valid_from"]), "ex_closed": long_date(claim["closed_date"]),
        "asof_first_date": short_date(first_asof["valuation_date"]),
        "asof_first_reserve": euros(first_asof["case_reserve"]), "asof_first_adj": first_asof["adjuster_id"],
        "asof_closed_date": short_date(closed_asof["valuation_date"]),
        "asof_closed_paid": euros(closed_asof["paid_to_date"]), "asof_closed_version": closed_asof["version"],
        "asof_final_date": short_date(final["valuation_date"]), "asof_final_paid": euros(final["paid_to_date"]),
        "n_quarters": len(L["as_of"]),
        "peak_open": thousands(peak["claims_open"]), "peak_date": long_date(peak["valuation_date"]),
        "first_q_reported": thousands(L["as_of"][0]["claims_reported"]),
        "first_q_open": thousands(L["as_of"][0]["claims_open"]),
        "reopen_table": reopen_table,
        "first_open_median": f'{summary["first open"]["median_days"]:.0f}',
        "reopened_median": f'{summary["reopened"]["median_days"]:.0f}',
        "closed_gap_median": f'{summary["closed before reopening"]["median_days"]:.0f}',
        "closed_gap_p90": f'{summary["closed before reopening"]["p90_days"]:.0f}',
        "d1_all": pct(d1_all["observed_share"], 1), "d1_benford": pct(d1_all["benford_share"], 1),
        "d1_rest": pct(d1_rest["observed_share"], 1),
        "chi2_all": thousands(b_all["chi2"]), "chi2_rest": thousands(b_rest["chi2"]),
        "p_all": power_of_ten_bound(b_all["log10_p_value"]), "p_rest": power_of_ten_bound(b_rest["log10_p_value"]),
        "n_all": thousands(b_all["n"]), "n_rest": thousands(b_rest["n"]),
        "recurring_count": P["ledger_recurring_amount_count"], "n_recurring": len(recurring),
        "recurring_list": ", ".join(f'{r["claim_amount"]:,.2f}'.removesuffix(".00") + f' ({thousands(r["claims"])} claims)'
                                    for r in recurring),
        "d7_rest": pct(next(d for d in b_rest["digits"] if d["digit"] == 7)["observed_share"], 1),
        "d7_benford": pct(next(d for d in b_rest["digits"] if d["digit"] == 7)["benford_share"], 1),
        "n_adjusters": len(adj), "z_lo": f'{z_lo["robust_z"]:.2f}'.replace("-", "−"), "z_hi": f'{z_hi["robust_z"]:.2f}',
        "z_hi_name": z_hi["adjuster_name"], "median_of_medians": euros(adj[0]["median_of_medians"]),
        "mad": euros(adj[0]["mad"]),
        "sql_exposure": sql_block(
            "Show the SQL: earned exposure by calendar year",
            "A year spine from <code>generate_series</code>, range-joined to every policy term it overlaps; each term's "
            "exposure is split pro rata to its days in each year.",
            ["marts/ledger/mart_ledger__exposure_by_year.sql"], "02_exposure_by_calendar_year"),
        "sql_asof": sql_block(
            "Show the SQL: the status history and the as-of join",
            "The type-2 dimension gives each version a <code>valid_from</code> and the next version's date as its "
            "<code>valid_to</code>; two <code>ASOF JOIN</code>s then read, for each quarter end, the latest version and "
            "the latest balance on or before it.",
            ["marts/ledger/dim_ledger__claim_status_scd2.sql", "marts/ledger/mart_ledger__claim_status_as_of.sql"],
            "10_as_of_joins"),
        "sql_episodes": sql_block(
            "Show the SQL: gaps and islands",
            "Two <code>row_number()</code>s, one over all a claim's versions and one over its versions with the same "
            "status: their difference is constant along a run of one status, so it names the run.",
            ["marts/ledger/mart_ledger__status_episodes.sql"], "11_gaps_and_islands"),
        "sql_benford": sql_block(
            "Show the SQL: Benford's first-digit test",
            "The first digit of each amount, counted against Benford's shares with a <code>cross join</code> to the "
            "nine digits so that an absent digit counts 0, and Pearson's chi-square with its p-value in closed form.",
            ["marts/ledger/mart_ledger__benford.sql"], "12_benford_first_digits"),
        "sql_adjusters": sql_block(
            "Show the SQL: robust z-scores per adjuster",
            "The median payment of each adjuster, against the median and the median absolute deviation of all of them.",
            ["marts/ledger/mart_ledger__adjuster_screen.sql"], "12_robust_z_by_adjuster"),
    }


def reopened_before(versions: list[dict], reopened: dict) -> str:
    """The date the example first closed: the start of the version before it reopened."""
    return versions[versions.index(reopened) - 1]["valid_from"]


def ledger_payload(res: dict) -> dict:
    L = res["ledger"]
    ex = L["example"]
    b = L["benford"]
    return {
        "asOf": L["as_of"],
        "example": {"claim": ex["claim"], "versions": ex["versions"], "transactions": ex["transactions"],
                    "asOf": ex["as_of"]},
        "benford": b,
        "benfordSamples": [
            {"key": "all amounts", "label": f'All amounts (n = {b["all amounts"]["n"]:,})', "short": "All amounts"},
            {"key": "without recurring amounts",
             "label": f'Without the {len(L["recurring_amounts"])} recurring amounts (n = {b["without recurring amounts"]["n"]:,})',
             "short": "Without recurring amounts"},
        ],
        "adjusters": L["adjuster_screen"],
    }


# ---------- the SQL console (console.html) ----------
# DuckDB-WASM, pinned: the console loads this release from cdn.jsdelivr.net when a reader
# first runs a query. Its DuckDB (1.4.3) runs every casebook query to the same results as
# the warehouse's, which scripts/check_console.cjs checks in a real browser.
DUCKDB_WASM = "1.32.0"

# where each casebook query's chapter is told in full
CASEBOOK_HOME = {
    "01_which_data_can_we_trust": "index.html#data",
    "02_exposure_by_calendar_year": "ledger.html#exposure",
    "03_frequency_and_severity_by_factor": "pricing.html#frequency",
    "04_credibility_for_small_regions": "pricing.html#credibility",
    "05_gini_of_a_rating_plan": "pricing.html#ranking",
    "06_minimum_bias_relativities": "pricing.html#relativities",
    "07_chain_ladder_and_mack": "index.html#chain-ladder",
    "08_did_the_intervals_hold": "index.html#backtest",
    "09_bornhuetter_ferguson_and_cape_cod": "index.html#methods",
    "10_as_of_joins": "ledger.html#as-of",
    "11_gaps_and_islands": "ledger.html#episodes",
    "12_benford_first_digits": "ledger.html#screening",
    "12_robust_z_by_adjuster": "ledger.html#screening",
}
CASEBOOK_NOTES = {
    "06_minimum_bias_relativities": "The slowest query here: the recursion takes 210 steps, "
                                    "which can take half a minute in a browser.",
}


def casebook() -> list[dict]:
    """Every casebook query with its chapter, question and the tables it reads, in the
    order the console lists them: by case, then by chapter."""
    case_of = {href: (name, data) for href, name, data in CASES}
    queries = []
    for path in sorted(CASEBOOK.glob("*.sql")):
        sql = path.read_text()
        first, second = sql.splitlines()[:2]
        title = re.fullmatch(r"-- Chapter (\d+)\. (.+)", first)
        reads = re.fullmatch(r"-- Reads: (.+)", second)
        if not (title and reads):
            raise ValueError(f"casebook/{path.name}: lines 1-2 must name the chapter and the tables it reads")
        home = CASEBOOK_HOME[path.stem]
        queries.append({
            "stem": path.stem, "chapter": int(title[1]), "title": title[2],
            "reads": [t.strip() for t in reads[1].split(",")], "sql": sql,
            "home": home, "case": case_of[home.split("#")[0]][0],
            "note": CASEBOOK_NOTES.get(path.stem, ""),
        })
    if {q["stem"] for q in queries} != set(CASEBOOK_HOME):
        raise ValueError("casebook/ and CASEBOOK_HOME name different queries")
    order = [href for href, _, _ in CASES]
    return sorted(queries, key=lambda q: (order.index(q["home"].split("#")[0]), q["chapter"], q["stem"]))


CASE_PHRASE = {"index.html": "the reserving case", "pricing.html": "the pricing case",
               "ledger.html": "the SQL patterns case"}


def query_meta(q: dict) -> str:
    """The line under a query's title: what it reads, where its chapter is, its source."""
    reads = ", ".join(f"<code>{html.escape(t)}</code>" for t in q["reads"])
    return (f'Reads {reads}. The chapter is told in <a href="{q["home"]}">{CASE_PHRASE[q["home"].split("#")[0]]}</a>; '
            f'the file is <a href="{REPO}/blob/main/casebook/{q["stem"]}.sql"><code>casebook/{q["stem"]}.sql</code></a>.')


def table_facts() -> list[dict]:
    """Rows, columns and file size of each table the console reads, from the files."""
    import duckdb  # only the console page needs it
    sys.path.insert(0, str(ROOT / "scripts"))
    from export_console_data import TABLES
    con = duckdb.connect()
    facts = []
    for name, (about, _) in TABLES.items():
        path = CONSOLE_DATA / f"{name}.parquet"
        if not path.exists():
            raise FileNotFoundError(f"{path.relative_to(ROOT)}: run `make results`")
        rows = con.execute("select sum(num_rows) from parquet_file_metadata(?)", [str(path)]).fetchall()[0][0]
        cols = len(con.execute("describe select * from read_parquet(?)", [str(path)]).fetchall())
        facts.append({"name": name, "about": about, "rows": int(rows), "columns": cols,
                      "bytes": path.stat().st_size})
    con.close()
    return facts


def megabytes(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e5 else f"{n / 1e3:.0f} KB"


def console_context() -> dict:
    queries, facts = casebook(), table_facts()
    lists, current = [], None
    for q in queries:
        if q["case"] != current:
            if current:
                lists.append("</ul></div>")
            current = q["case"]
            data = next(d for _, n, d in CASES if n == current)
            lists.append(f'<div class="ch-group"><p class="ch-case">{current}<span>{data}</span></p><ul class="ch-list">')
        lists.append(f'<li><a href="#{q["stem"]}" data-stem="{q["stem"]}"><span class="ch-n">{q["chapter"]}</span>'
                     f'<span class="ch-q">{html.escape(q["title"])}</span></a></li>')
    lists.append("</ul></div>")
    first = queries[0]
    tables = "".join(
        f'<tr><td><a href="data/{f["name"]}.parquet" download><code>{f["name"]}</code></a></td>'
        f'<td>{html.escape(f["about"])}</td><td class="num">{f["rows"]:,}</td>'
        f'<td class="num">{f["columns"]}</td><td class="num">{megabytes(f["bytes"])}</td></tr>'
        for f in facts)
    readers = {t: sorted({q["chapter"] for q in queries if t in q["reads"]}) for t in (f["name"] for f in facts)}
    if any(not v for v in readers.values()):
        raise ValueError(f"a published table no query reads: {[t for t, v in readers.items() if not v]}")
    return {
        "author": AUTHOR, "repo": REPO, "pages_url": PAGES_URL, "portfolio_url": PORTFOLIO_URL,
        "cases_nav": cases_nav("console.html"),
        "n_queries": len(queries), "n_tables": len(facts), "last_chapter": max(q["chapter"] for q in queries),
        "total_size": megabytes(sum(f["bytes"] for f in facts)),
        "chapter_list": "".join(lists), "tables_rows": tables,
        "first_title": f'Chapter {first["chapter"]}. {html.escape(first["title"])}',
        "first_meta": query_meta(first), "first_sql": html.escape(first["sql"]),
        "first_stem": first["stem"], "duckdb_wasm": DUCKDB_WASM,
    }


def console_payload() -> dict:
    sys.path.insert(0, str(ROOT / "scripts"))
    from export_console_data import TABLES
    return {
        "duckdb_wasm": DUCKDB_WASM,
        "tables": list(TABLES),
        "queries": [{**{k: q[k] for k in ("stem", "chapter", "title", "sql", "note")}, "meta": query_meta(q)}
                    for q in casebook()],
    }


# ---------- chapter 13, query performance (performance.html) ----------
PERFORMANCE = RESULTS / "performance.json"
PERFORMANCE_OUT = ROOT / "docs" / "performance.html"
# the order of the timings table, and the section each row is told in
PERF_ORDER = [("planner_statistics", "Postgres", "statistics", "A-priori loss ratios, staging statistics"),
              ("repeated_hash", "Postgres", "hash", "Bootstrap reserve draws, the hash CTE"),
              ("repeated_hash", "DuckDB", "hash", "Bootstrap reserve draws, the hash CTE"),
              ("pre_aggregation", "Postgres", "pre-aggregation", "Mean draw factor by line, pre-aggregated"),
              ("pre_aggregation", "DuckDB", "pre-aggregation", "Mean draw factor by line, pre-aggregated"),
              ("parquet_layout", "DuckDB", "layout", "One book from Parquet, file sorted by book")]


def seconds(v: float) -> str:
    return f"{v:.3f}" if v < 1 else f"{v:.1f}" if v < 100 else thousands(v)


def ratio(before: float, after: float) -> str:
    r = before / after
    if r < 1:
        return f"slower ({r:.1f}×)"
    return f"{r:.1f}×" if r < 10 else f"{r:.0f}×"


def code_block(title: str, note: str, code: str) -> str:
    return (f'<details class="sql"><summary>{title}</summary>\n<p class="sql-note">{note}</p>\n'
            f'<pre class="code"><code>{highlight(code.rstrip())}</code></pre>\n</details>')


def performance_context(perf: dict | None = None) -> dict:
    perf = perf or json.loads(PERFORMANCE.read_text())
    cases = {(c["id"], c["engine"]): c for c in perf["cases"]}
    if set(cases) != {(i, e) for i, e, _, _ in PERF_ORDER}:
        raise ValueError(f"{PERFORMANCE.name} holds other cases than the page tells: {sorted(cases)}")
    stats, hash_pg, hash_dk = cases["planner_statistics", "Postgres"], cases["repeated_hash", "Postgres"], cases["repeated_hash", "DuckDB"]
    pre_pg, pre_dk, layout = cases["pre_aggregation", "Postgres"], cases["pre_aggregation", "DuckDB"], cases["parquet_layout", "DuckDB"]
    sb, sa = stats["before"], stats["after"]
    finished = sb["finished"]
    timeout = sb.get("stopped_after")
    b_stats = sb["seconds"] if finished else timeout

    # narrative guards: the page's sentences must stay true
    for c in perf["cases"]:
        # None means not compared, allowed only where the slow side was stopped before it finished
        check(c["same_answer"] is True or (c["same_answer"] is None and c["before"].get("finished") is False),
              f"{c['id']} on {c['engine']} gives the same answer both ways")
    check(stats["plan"]["same_as_main_build"], "the tuned a-priori model matches the main Postgres build")
    check(sb["years_estimated"] < stats["plan"]["years_actual"] / 10, "untuned, Postgres guessed far too few rows")
    rep_b, rep_a = sb["repeated"], sa["repeated"]
    if finished:
        check(rep_b["node"] == "Aggregate" and rep_b["loops"] == stats["plan"]["years_actual"],
              "the repeated step is the pooled median, run once per accident year")
        check(rep_b["outer_estimated"] <= 10 < 1000 < rep_b["outer_actual"],
              "the nested loop expected a handful of outer rows and got thousands")
        check(rep_b["seconds"] > 0.8 * sb["seconds"], "the repeated median is most of the time")
    check(rep_a is None or rep_a["seconds"] < 0.5 * sa["seconds"], "tuned, no repeated step dominates")
    check(b_stats / sa["seconds"] > 10, "statistics made the a-priori model more than ten times faster")
    check(hash_pg["before"]["hash_calls_in_plan"] > hash_pg["after"]["hash_calls_in_plan"],
          "materializing the CTE cut the hash calls in Postgres's plan")
    check(hash_pg["before"]["seconds"] > 1.5 * hash_pg["after"]["seconds"], "the materialized CTE was faster on Postgres")
    check(pre_pg["after"]["join_rows"] < pre_pg["before"]["join_rows"] / 100, "pre-aggregation sent far fewer rows through the join")
    check(layout["after"]["row_groups_scanned"] == 1 and layout["before"]["row_groups_scanned"] == layout["before"]["row_groups"],
          "the book-ordered file is read in one row group, the draw-ordered one in all of them")
    check(layout["before"]["seconds"] > 3 * layout["after"]["seconds"], "the sorted file was read several times faster")

    rows = []
    for cid, engine, anchor, name in PERF_ORDER:
        c = cases[cid, engine]
        b, a = c["before"], c["after"]
        if cid == "planner_statistics":
            before_s = seconds(b["seconds"]) if finished else f"over {thousands(timeout)}"
            faster = ratio(b_stats, a["seconds"]) if finished else f"over {ratio(timeout, a['seconds'])}"
            plan = (f"{thousands(b['years_estimated'])} accident years expected, {thousands(c['plan']['years_actual'])} "
                    f"came; one median recomputed {thousands(b['repeated']['loops'])} times" if finished else
                    f"{thousands(b['years_estimated'])} accident years expected, {thousands(c['plan']['years_actual'])} came")
        else:
            before_s, faster = seconds(b["seconds"]), ratio(b["seconds"], a["seconds"])
            if cid == "repeated_hash" and engine == "Postgres":
                plan = f"the hash called {b['hash_calls_in_plan']} times in the plan, then {a['hash_calls_in_plan']}"
            elif cid == "repeated_hash":
                plan = "DuckDB's plan does not list its expressions"
            elif cid == "pre_aggregation":
                plan = f"{thousands(b['join_rows'])} rows out of the join, then {thousands(a['join_rows'])}"
            else:
                plan = f"{b['row_groups_scanned']} of {b['row_groups']} row groups read, then {a['row_groups_scanned']}"
        rows.append(f'<tr><td><a href="#{anchor}">{name}</a></td><td>{engine}</td><td class="num">{before_s}</td>'
                    f'<td class="num">{seconds(a["seconds"])}</td><td class="num">{faster}</td><td>{plan}</td></tr>')

    m = perf["machine"]
    machine = f"{m['cpus']} CPU cores ({m['system']}, {m['machine']})"
    return {
        "author": AUTHOR, "repo": REPO, "pages_url": PAGES_URL, "portfolio_url": PORTFOLIO_URL,
        "cases_nav": cases_nav("performance.html"),
        "machine": machine, "made": perf["made"], "repeats": perf["repeats"],
        "duckdb_version": m["duckdb"], "postgres_version": m["postgres"],
        "machine_sentence": f"Every time here was taken on one machine, {machine}, on {perf['made']}, "
                            f"with DuckDB {m['duckdb']} and PostgreSQL {m['postgres']} on the same host.",
        "timings_rows": "".join(rows),
        "timeout_note": ("" if finished else
                         f"The a-priori model without statistics was stopped after {thousands(timeout)} seconds, "
                         "so its row gives a lower bound. "),
        # the statement
        "stats_before": f"&gt;{thousands(timeout)}" if not finished else seconds(sb["seconds"]),
        "stats_after": seconds(sa["seconds"]),
        "stats_ratio": (f"&gt;{ratio(timeout, sa['seconds'])}" if not finished else ratio(sb["seconds"], sa["seconds"])),
        "stats_before_label": "staging views, no statistics",
        "hash_before_label": "the hash recomputed",
        "hash_before": seconds(hash_pg["before"]["seconds"]), "hash_after": seconds(hash_pg["after"]["seconds"]),
        "hash_ratio": ratio(hash_pg["before"]["seconds"], hash_pg["after"]["seconds"]),
        # statistics
        "stats_est_rows": thousands(sb["years_estimated"]), "stats_true_rows": thousands(stats["plan"]["years_actual"]),
        "stats_est_after": thousands(sa["years_estimated"]),
        "stats_mechanism": statistics_mechanism(sb, rep_b, finished, timeout),
        "same_answer_scope": "" if finished else " wherever both finished",
        "same_answer_stopped": "" if finished else (
            " The a-priori model without statistics was stopped at the time limit, so it has no answer to compare; "
            "its version with statistics is compared with the main Postgres build instead."),
        "same_answer_sentence": (
            "Every pair gives the same answer: the study compares the two results, row for row, to a relative "
            "10<sup>−9</sup>." if finished else
            "Every pair that finished gives the same answer: the study compares the two results, row for row, to a "
            "relative 10<sup>−9</sup>. The a-priori model without statistics was stopped, so only its result with "
            "them is compared, with the main Postgres build's."),
        "stats_after_repeat": ("and no step of the plan ran more than once" if rep_a is None else
                               f"the costliest step a nested loop repeated ran {thousands(rep_a['loops'])} times at "
                               f"{rep_a['ms_per_loop']:.1f} ms, {seconds(rep_a['seconds'])} seconds in all"),
        # hash
        "hash_calls_before": hash_pg["before"]["hash_calls_in_plan"], "hash_calls_after": hash_pg["after"]["hash_calls_in_plan"],
        "hash_draws": hash_pg["plan"]["draws"],
        # pre-aggregation
        "preagg_table_rows": thousands(layout["plan"]["table_rows"]),
        "preagg_before_rows": thousands(pre_pg["before"]["join_rows"]), "preagg_after_rows": thousands(pre_pg["after"]["join_rows"]),
        # layout
        "layout_rows": thousands(layout["plan"]["table_rows"]), "layout_mb": layout["before"]["megabytes"],
        "layout_book_rows": thousands(layout["plan"]["book_rows"]), "layout_groups": layout["before"]["row_groups"],
        "layout_before_groups": layout["before"]["row_groups_scanned"], "layout_after_groups": layout["after"]["row_groups_scanned"],
        "layout_before_ms": f"{1000 * layout['before']['seconds']:.0f}", "layout_after_ms": f"{1000 * layout['after']['seconds']:.0f}",
        **performance_sentences(perf, cases),
        "sql_statistics": code_block(
            "The fix, in dbt_project.yml and macros/postgres.sql",
            "Staging is a table on Postgres, and every table is analysed once built; "
            "<code>postgres_tuning: false</code> turns both off for the study.",
            "-- dbt_project.yml, models: staging:\n"
            + re.search(r"\+materialized: .*postgres_tuning.*", (ROOT / "dbt" / "dbt_project.yml").read_text()).group(0)
            + "\n\n"
            + "-- macros/postgres.sql, run after every model (+post-hook)\n"
            + macro_source("postgres.sql", "analyze_on_postgres")),
        "sql_hash": code_block(
            "The CTE, in macros/gamma.sql",
            "<code>materialize_hashes: false</code> drops the keyword for the study.",
            re.search(r"    -- materialized:.*?from candidates\n    \),", (MACROS / "gamma.sql").read_text(), re.S).group(0)),
        "sql_preagg": code_block("Both queries", "Join first, then aggregate; and aggregate first, then join. "
                                 "Both run unchanged on DuckDB and Postgres.",
                                 "-- before\n" + pre_dk["before_sql"] + "\n\n-- after\n" + pre_dk["after_sql"]),
        "sql_layout": code_block("The two files and the query", "Each file holds every row; only the order differs.",
                                 "copy (select * from int_bootstrap__draw_factors\n"
                                 "      order by replicate, draw, triangle_id, dev_lag) to 'draws_by_draw.parquet';\n"
                                 "copy (select * from int_bootstrap__draw_factors\n"
                                 "      order by triangle_id, replicate, draw, dev_lag) to 'draws_by_book.parquet';\n\n"
                                 + layout_queries(layout["sql"])),
    }


def layout_queries(sql: str) -> str:
    """The layout query as it runs on each file the two copy statements write: the study
    records it once, against a placeholder name."""
    if sql.count("draws.parquet") != 1:
        raise ValueError("the layout query no longer reads the placeholder file draws.parquet")
    sql = (sql.replace(" from ", "\nfrom ").replace(" where ", "\nwhere ")
           .replace(" group by ", "\ngroup by ").replace(" order by ", "\norder by "))
    return "\n\n".join(f"-- {side}\n" + sql.replace("draws.parquet", f"draws_by_{order}.parquet") + ";"
                         for side, order in (("before", "draw"), ("after", "book")))


def statistics_mechanism(before: dict, rep: dict | None, finished: bool, timeout: float | None) -> str:
    """What the untuned plan did: from EXPLAIN ANALYZE when the query finished, from the
    estimated plan alone when it was stopped."""
    if not finished:
        joins = ", ".join(f"{n} {k.lower()}{'s' if n != 1 else ''}" for k, n in before["joins"].items())
        return (f"The query was stopped after {thousands(timeout)} seconds, before <code>EXPLAIN ANALYZE</code> "
                f"could report what each step did. Its plan, from <code>EXPLAIN</code> alone, has {joins}.")
    rows = lambda n: f"{thousands(n)} row" + ("" if n == 1 else "s")  # noqa: E731
    return ("On that estimate it put the pooled spread of the a priori, a single median over every book's log "
            "deviations, on the inner side of a nested loop whose outer side it expected to return "
            f"{rows(rep['outer_estimated'])}. A nested loop runs its inner side once for each outer row. "
            f"{rows(rep['outer_actual'])} came, and the median was computed {thousands(rep['loops'])} times, "
            f"{rep['ms_per_loop']:.0f} ms each: {seconds(rep['seconds'])} of the {seconds(before['seconds'])} "
            "seconds the query took.")


def performance_sentences(perf: dict, cases: dict) -> dict:
    """The sentences whose claim depends on which way a timing came out."""
    hb, ha = cases["repeated_hash", "DuckDB"]["before"]["seconds"], cases["repeated_hash", "DuckDB"]["after"]["seconds"]
    pb, pa = cases["pre_aggregation", "Postgres"]["before"]["seconds"], cases["pre_aggregation", "Postgres"]["after"]["seconds"]
    db, da = cases["pre_aggregation", "DuckDB"]["before"]["seconds"], cases["pre_aggregation", "DuckDB"]["after"]["seconds"]
    close = lambda b, a: max(b, a) / min(b, a) < 1.25  # noqa: E731
    hp = cases["repeated_hash", "Postgres"]
    pg_gain, duck_gain = hp["before"]["seconds"] / hp["after"]["seconds"], hb / ha
    check(duck_gain < pg_gain, "the keyword gained DuckDB less than Postgres")
    duck_way = ("a smaller gain than on Postgres" if duck_gain > 1.1 else
                "so the keyword made it slower there" if duck_gain < 0.9 else "about the same")
    duck_hash = (f"there the build took {seconds(hb)} seconds without the keyword and {seconds(ha)} with it, "
                 f"{duck_way}. DuckDB's plan does not list the expressions it computes, so the study can time it "
                 "but not count its hash calls.")
    check(pb > 1.25 * pa, "pre-aggregation made the Postgres query faster")
    if close(db, da):
        pre = (f"On Postgres that took the query from {seconds(pb)} seconds to {seconds(pa)}. On DuckDB it made "
               f"little difference, {seconds(db)} seconds and {seconds(da)}: there, joining every draw cost about "
               "what the aggregation that replaces the join costs. The rewrite pays where a join is expensive.")
    elif db > da:
        pre = (f"On Postgres that took the query from {seconds(pb)} seconds to {seconds(pa)}, and on DuckDB from "
               f"{seconds(db)} to {seconds(da)}.")
    else:
        pre = (f"On Postgres that took the query from {seconds(pb)} seconds to {seconds(pa)}. On DuckDB it was slower, "
               f"{seconds(da)} seconds against {seconds(db)}: there the extra aggregation cost more than the join it saved.")
    duck_note = ("its staging model has always been a view, and the keyword that fixed the sampler on Postgres "
                 + ("changed its time much less." if duck_gain > 1.1 else
                    "made it slower there." if duck_gain < 0.9 else "made little difference to its time."))
    return {"duck_hash_sentence": duck_hash, "preagg_sentence": pre, "duck_note": duck_note}


def render_performance(perf: dict | None = None) -> str:
    """Chapter 13, query performance, docs/performance.html: from results/performance.json,
    or from `perf` where a test passes one."""
    return assemble("performance.html", performance_context(perf), {})


def fill(template: str, ctx: dict) -> str:
    for k, v in ctx.items():
        template = template.replace("[[" + k + "]]", str(v))
    if "[[" in template:
        start = template.index("[[")
        raise KeyError(f"unfilled placeholder near: {template[start:start + 40]}")
    return template


def assemble(template: str, ctx: dict, data: dict) -> str:
    href = "index.html" if template == "page.html" else template
    shared = {"bar_tools": (ASSETS / "bar-tools.html").read_text().rstrip(), "quick_menu": quick_menu(href)}
    page = add_anchors(fill((ASSETS / template).read_text(), {**shared, **ctx}))
    data_js = "window.CASE_DATA = " + json.dumps(data, separators=(",", ":")) + ";"
    page = page.replace("/*__STYLE__*/", (ASSETS / "style.css").read_text())
    page = page.replace("/*__DATA__*/", data_js.replace("</", "<\\/"))
    page = page.replace("/*__MOTION__*/", (ASSETS / "motion.js").read_text())
    page = page.replace("/*__CHARTS__*/", (ASSETS / "charts.js").read_text())
    page = page.replace("/*__UI__*/", (ASSETS / "ui.js").read_text())
    page = page.replace("/*__CONSOLE__*/", (ASSETS / "console.js").read_text())
    return page


def render() -> str:
    """The reserving case, docs/index.html."""
    res, books = load()
    return assemble("page.html", {**context(res), "cases_nav": cases_nav("index.html")}, payload(res, books))


def render_pricing() -> str:
    """The pricing case, docs/pricing.html."""
    res, _ = load()
    return assemble("pricing.html", {**pricing_context(res), "cases_nav": cases_nav("pricing.html")},
                    pricing_payload(res))


def render_ledger() -> str:
    """SQL patterns on the synthetic ledger, docs/ledger.html."""
    res, _ = load()
    return assemble("ledger.html", {**ledger_context(res), "cases_nav": cases_nav("ledger.html")},
                    ledger_payload(res))


def render_console() -> str:
    """The SQL console, docs/console.html."""
    return assemble("console.html", console_context(), console_payload())


def main() -> int:
    # build every page before writing any, so a failed check leaves the old set whole
    page, pricing, ledger, console = render(), render_pricing(), render_ledger(), render_console()
    performance = render_performance()
    index = render_search_index({"index.html": page, "pricing.html": pricing, "ledger.html": ledger,
                                 "console.html": console, "performance.html": performance})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page)
    PRICING_OUT.write_text(pricing)
    LEDGER_OUT.write_text(ledger)
    CONSOLE_OUT.write_text(console)
    PERFORMANCE_OUT.write_text(performance)
    SEARCH_OUT.write_text(index)
    (OUT.parent / ".nojekyll").touch()
    fonts = OUT.parent / "fonts"
    if fonts.exists():
        shutil.rmtree(fonts)
    shutil.copytree(FONTS, fonts)
    print(f"wrote {OUT.relative_to(ROOT)} ({len(page) / 1024:.0f} KB), {PRICING_OUT.relative_to(ROOT)}, "
          f"{LEDGER_OUT.relative_to(ROOT)}, {CONSOLE_OUT.relative_to(ROOT)}, {PERFORMANCE_OUT.relative_to(ROOT)} "
          f"and {SEARCH_OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
