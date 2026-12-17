"""The published page must be current and complete."""
import html
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_report  # noqa: E402


def test_committed_page_is_current():
    committed = (ROOT / "docs" / "index.html").read_text()
    assert committed == build_report.render(), (
        "docs/index.html is stale: run `make report` and commit the result")


def test_page_has_no_placeholders_and_every_chart_has_a_function():
    page = build_report.render()
    # [[name]] placeholders; the JSON payload legitimately contains nested arrays "[["
    assert not re.search(r"\[\[[a-z0-9_]+\]\]", page) and "/*__" not in page
    charts_js = (ROOT / "report" / "charts.js").read_text()
    registered = set(re.search(r"const charts = \{([^}]*)\}", charts_js).group(1).replace(" ", "").split(","))
    used = set(re.findall(r'data-chart="([^"]+)"', page))
    assert used and used <= registered


def test_sql_shown_is_each_model_verbatim():
    page = build_report.render()
    blocks = re.findall(
        r'<a href="[^"]*/dbt/models/([^"]+)"><code>[^<]+</code></a>.*?</p>\s*'
        r'<pre class="code"><code>(.*?)</code></pre>', page, re.S)
    assert {rel for rel, _ in blocks} == {
        "intermediate/int_quality__triangle_rules.sql",
        "intermediate/int_reserving__development_factors.sql",
        "marts/reserving/fct_reserve_by_accident_year.sql",
        "marts/reserving/fct_reserve_estimate.sql",
    }
    for rel, code in blocks:
        shown = html.unescape(re.sub(r"<[^>]+>", "", code))
        assert shown == (ROOT / "dbt" / "models" / rel).read_text().rstrip(), (
            f"the page does not show {rel} as written")
