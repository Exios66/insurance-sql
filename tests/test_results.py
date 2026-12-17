"""The committed results and the documents quoting them must match the pipeline."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from export_results import build_results, write_backtest_csv  # noqa: E402


def test_committed_results_are_current(warehouse):
    committed = json.loads((ROOT / "results" / "results.json").read_text())
    assert committed == json.loads(json.dumps(build_results(warehouse))), (
        "results/results.json is stale: run `make results` and review the diff")


def test_committed_backtest_csv_is_current(warehouse, tmp_path):
    fresh = tmp_path / "backtest_by_triangle.csv"
    write_backtest_csv(warehouse, fresh)
    committed = (ROOT / "results" / "backtest_by_triangle.csv").read_bytes()
    assert committed == fresh.read_bytes(), (
        "results/backtest_by_triangle.csv is stale: run `make results` and review the diff")


def test_headline_quoted_in_docs():
    res = json.loads((ROOT / "results" / "results.json").read_text())
    total = next(r for r in res["backtest_by_lob"] if r["lob"] == "all")
    # each number in the sentence that states it, so a stale headline cannot pass just
    # because the same number survives elsewhere in the document
    ci = res["uncertainty"]["coverage_95_ci"]
    quoted = [
        f"{total['triangles']} US insurer",
        f"captured only {round(total['coverage_95'] * 100)}%",
        f"intervals only {round(total['coverage_50'] * 100)}%",
        f"95% CI {100 * ci[0]:.0f}–{100 * ci[1]:.0f}%",
        f"{total['median_error_pct_of_reserve'] * 100:+.1f}% of the reserve",
        f"ultimate {res['reference_mack_1993']['ultimate']:,.0f}",
        f"standard error {res['reference_mack_1993']['mack_se']:,.0f}",
    ]
    for doc in ("README.md", "DESIGN.md"):
        text = (ROOT / doc).read_text()
        for q in quoted:
            assert q in text, f"{doc} does not quote the current result {q}"
