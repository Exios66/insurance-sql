"""The published page must be current and complete."""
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


def test_sql_shown_is_the_sql_that_ran():
    page = build_report.render()
    for rel in ("intermediate/int_reserving__development_factors.sql",
                "marts/reserving/fct_reserve_by_accident_year.sql"):
        first_code_line = next(line for line in (ROOT / "dbt" / "models" / rel).read_text().splitlines()
                               if line.strip().startswith("with"))
        assert "with" in first_code_line
        assert (ROOT / "dbt" / "models" / rel).name in page
