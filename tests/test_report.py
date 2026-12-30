"""The published page must be current and complete."""
import html
import json
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_report  # noqa: E402


PAGES = {"index.html": build_report.render, "pricing.html": build_report.render_pricing,
         "ledger.html": build_report.render_ledger, "console.html": build_report.render_console,
         "performance.html": build_report.render_performance}
CASE_PAGES = [name for name in PAGES if name not in ("console.html", "performance.html")]


@pytest.mark.parametrize("name", PAGES)
def test_committed_page_is_current(name):
    committed = (ROOT / "docs" / name).read_text()
    assert committed == PAGES[name](), (
        f"docs/{name} is stale: run `make report` and commit the result")


@pytest.mark.parametrize("name", PAGES)
def test_page_has_no_placeholders_and_every_chart_has_a_function(name):
    page = PAGES[name]()
    # [[name]] placeholders; the JSON payload legitimately contains nested arrays "[["
    assert not re.search(r"\[\[[a-z0-9_]+\]\]", page) and "/*__" not in page
    charts_js = (ROOT / "report" / "charts.js").read_text()
    registered = set(re.split(r"[\s,]+", re.search(r"const charts = \{([^}]*)\}", charts_js).group(1).strip()))
    used = set(re.findall(r'data-chart="([^"]+)"', page))
    assert used <= registered and (used or name in ("console.html", "performance.html"))


SQL_SHOWN = {
    "index.html": {
        ("models", "intermediate/int_quality__triangle_rules.sql"),
        ("macros", "chain_ladder.sql#chain_ladder_development_factors"),
        ("macros", "chain_ladder.sql#chain_ladder_reserve_by_accident_year"),
        ("macros", "chain_ladder.sql#chain_ladder_reserve_totals"),
        ("models", "intermediate/int_bootstrap__draw_factors.sql"),
        ("models", "marts/reserving/fct_reserve_apriori.sql"),
        ("models", "marts/reserving/fct_method_reserve_draws.sql"),
        ("models", "marts/reserving/mart_benchmark__point_estimates.sql"),
    },
    "pricing.html": {
        ("models", "marts/pricing/mart_pricing__one_way.sql"),
        ("models", "marts/pricing/mart_pricing__region_credibility.sql"),
        ("models", "marts/pricing/fct_pricing__relativities.sql"),
        ("macros", "lorenz.sql#lorenz_points"),
        ("models", "marts/pricing/mart_pricing__gini.sql"),
    },
    "ledger.html": {
        ("models", "marts/ledger/mart_ledger__exposure_by_year.sql"),
        ("models", "marts/ledger/dim_ledger__claim_status_scd2.sql"),
        ("models", "marts/ledger/mart_ledger__claim_status_as_of.sql"),
        ("models", "marts/ledger/mart_ledger__status_episodes.sql"),
        ("models", "marts/ledger/mart_ledger__benford.sql"),
        ("models", "marts/ledger/mart_ledger__adjuster_screen.sql"),
    },
}


@pytest.mark.parametrize("name", CASE_PAGES)
def test_sql_shown_is_each_model_or_macro_verbatim(name):
    page = PAGES[name]()
    blocks = re.findall(
        r'<a href="[^"]*/dbt/(models|macros)/([^"]+)"><code>([^<]+)</code></a>.*?</p>\s*'
        r'<pre class="code"><code>(.*?)</code></pre>', page, re.S)
    shown = {(kind, rel if kind == "models" else f"{rel}#{name}"): code for kind, rel, name, code in blocks}
    assert set(shown) == SQL_SHOWN[name]
    for (kind, rel), code in shown.items():
        text = html.unescape(re.sub(r"<[^>]+>", "", code))
        if kind == "models":
            want = (ROOT / "dbt" / "models" / rel).read_text().rstrip()
        else:
            file, name = rel.split("#")
            source = (ROOT / "dbt" / "macros" / file).read_text()
            start = source.index("{% macro " + name + "(")
            want = source[start:source.index("{% endmacro %}", start) + len("{% endmacro %}")]
        assert text == want, f"the page does not show {rel} as written"


def test_chart_payload_keeps_the_exported_precision():
    # rounding to whole units would move small books (an estimate of 1.35 drawn as 1)
    res, books = build_report.load()
    rows = build_report.payload(res, books)["books"]
    assert len(rows) == len(books)
    cols = ("estimated_reserve", "actual_reserve", "reserve_p02_5", "reserve_p97_5")
    for row, book in zip(rows, books):
        assert row[3:7] == [float(book[c]) for c in cols], f"{book['triangle_id']} lost precision"


def test_chart_bands_hold_the_books_the_warehouse_put_in_them(warehouse):
    # The chart orders books by the exported width rank and cuts bands at the exported
    # counts; recompute quarter membership independently and compare book by book.
    res, books = build_report.load()
    rows = sorted(build_report.payload(res, books)["books"], key=lambda r: r[9])
    shown, start = {}, 0
    for band in res["by_interval_width"]:
        for r in rows[start:start + band["triangles"]]:
            shown[r[0]] = band["width_quartile"]
        start += band["triangles"]
    expected = dict(warehouse.sql("""
        select triangle_id, ntile(4) over (order by mack_cv, triangle_id)
        from fct_reserve_backtest where is_scored""").fetchall())
    assert shown == expected


def test_published_fonts_match_the_report_fonts():
    # the page loads its fonts from docs/fonts/, copied there by `make report`
    src = {p.name: p.read_bytes() for p in (ROOT / "report" / "fonts").iterdir()}
    out = {p.name: p.read_bytes() for p in (ROOT / "docs" / "fonts").iterdir()}
    assert src == out, "docs/fonts is stale: run `make report` and commit the result"
    page = build_report.render() + build_report.render_pricing() + build_report.render_ledger()
    used = set(re.findall(r'url\("fonts/([^"]+)"\)', page)) | set(re.findall(r'href="fonts/([^"]+)"', page))
    assert used and used <= set(out)


def test_print_uses_the_light_ink_in_every_theme():
    # paper is white, so a reader in dark mode must not print pale ink
    css = (ROOT / "report" / "style.css").read_text()

    def tokens(block: str) -> dict:
        return dict(re.findall(r"(--[a-z0-9-]+):\s*([^;]+);", block))

    light = tokens(re.search(r":root \{\n  color-scheme: light;(.*?)\n\}", css, re.S).group(1))
    print_block = css[css.index("@media print"):]
    printed = tokens(re.search(r':root\[data-theme="dark"\][^{]*\{(.*?)\}', print_block, re.S).group(1))
    colours = {k: v for k, v in light.items() if k not in ("--serif", "--sans", "--mono")}
    assert colours and all(printed.get(k) == v for k, v in colours.items())


def console_payload(page: str) -> dict:
    data = re.search(r"window\.CASE_DATA = (\{.*?\});</script>", page, re.S).group(1)
    return json.loads(data.replace("<\\/", "</"))


def test_every_theme_colour_cross_fades():
    """A token left out snaps to the new theme while the rest of the page is still fading."""
    css = (ROOT / "report" / "style.css").read_text()
    token = r"(--[\w-]+):\s*(#\w+|rgba?\([^)]*\))"
    light = dict(re.findall(token, re.search(r"^:root \{(.*?)^\}", css, re.S | re.M)[1]))
    dark = dict(re.findall(token, re.search(r'^:root\[data-theme="dark"\] \{(.*?)^\}', css, re.S | re.M)[1]))
    assert light.keys() == dark.keys()
    registered = dict(re.findall(r'@property (--[\w-]+) \{ syntax: "<color>"; inherits: true; initial-value: (.*?); \}', css))
    assert registered == light
    fading = re.search(r"html\.theme-switching \{.*?transition-property: (.*?);", css, re.S)[1]
    assert set(re.findall(r"--[\w-]+", fading)) == light.keys()


def test_console_carries_every_casebook_query_verbatim():
    page = build_report.render_console()
    data = console_payload(page)
    files = {p.stem: p.read_text() for p in (ROOT / "casebook").glob("*.sql")}
    assert {q["stem"]: q["sql"] for q in data["queries"]} == files
    # the first query is in the page itself, so it reads without JavaScript
    first = data["queries"][0]
    shown = re.search(r'<textarea id="sql"[^>]*>(.*?)</textarea>', page, re.S).group(1)
    assert html.unescape(shown) == first["sql"]
    for q in data["queries"]:
        assert f'data-stem="{q["stem"]}"' in page


def test_console_lists_and_links_every_published_table():
    from export_console_data import TABLES
    page = build_report.render_console()
    assert console_payload(page)["tables"] == list(TABLES)
    for name in TABLES:
        assert f'href="data/{name}.parquet" download' in page
        assert (ROOT / "docs" / "data" / f"{name}.parquet").exists()


@pytest.mark.parametrize("name", CASE_PAGES)
def test_every_run_link_opens_a_casebook_query(name):
    stems = {p.stem for p in (ROOT / "casebook").glob("*.sql")}
    links = re.findall(r'href="console\.html#([^"]+)"', PAGES[name]())
    assert links and set(links) <= stems


def test_every_page_has_the_five_tabs():
    for name, render in PAGES.items():
        tabs = re.search(r'<nav class="cases"[^>]*>(.*?)</nav>', render(), re.S).group(1)
        assert re.findall(r'href="([^"]+)"', tabs) == ["index.html", "pricing.html", "ledger.html", "console.html",
                                                       "performance.html"]
        assert re.findall(r'href="([^"]+)" aria-current="page"', tabs) == [name]


def test_committed_search_index_is_current():
    committed = (ROOT / "docs" / "search-index.js").read_text()
    assert committed == build_report.render_search_index(), (
        "docs/search-index.js is stale: run `make report` and commit the result")


def test_every_search_result_opens_a_real_place():
    pages = {name: render() for name, render in PAGES.items()}
    stems = {p.stem for p in (ROOT / "casebook").glob("*.sql")}
    entries = build_report.search_index(pages)
    for e in entries:
        page, _, anchor = e["url"].partition("#")
        ids = re.findall(r'\bid="([^"]+)"', pages[page])
        assert not anchor or ids.count(anchor) == 1 or (page == "console.html" and anchor in stems), e
        assert e["title"] and "<" not in e["title"] + e["text"], e
    # every chart, glossary term, query and published table can be found
    everything = re.sub(r"<script>.*?</script>", "", "".join(pages.values()), flags=re.S)
    kinds = [e["kind"] for e in entries]
    assert kinds.count("Chart") == everything.count("<figure")
    assert kinds.count("Term") == everything.count("<dt ") and "<dt>" not in everything
    assert kinds.count("Query") == len(stems)
    assert kinds.count("Table") == len(console_payload(pages["console.html"])["tables"])


@pytest.mark.parametrize("name", PAGES)
def test_quick_menu_leads_to_the_next_page_and_the_portfolio(name):
    menu = re.search(r'<nav class="quick".*?</nav>', PAGES[name](), re.S).group(0)
    links = re.findall(r'<a href="([^"]+)"', menu)
    order = list(dict.fromkeys(h for h, _, _ in build_report.TABS))
    following = order[(order.index(name) + 1) % len(order)]
    assert following in links and name not in links and len(links) == len(set(links))
    assert any(h.startswith(build_report.PORTFOLIO_URL) for h in links)
