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


def _pct(x: float) -> str:
    """A share as the documents print it: whole percent, true minus sign."""
    return f"{100 * x:.0f}".replace("-", "\u2212")


def test_headline_quoted_in_docs():
    res = json.loads((ROOT / "results" / "results.json").read_text())
    total = next(r for r in res["backtest_by_lob"] if r["lob"] == "all")
    unc = res["uncertainty"]
    (lo95, hi95), (lo50, hi50) = unc["coverage_95_ci"], unc["coverage_50_ci"]
    gap_lo, gap_hi = unc["q1_minus_rest_ci"]
    q = {w["width_quartile"]: w["coverage_95"] for w in res["by_interval_width"]}
    # Each figure inside the sentence that states it, bound to its nominal level, so a
    # stale or swapped figure cannot pass because the same number survives elsewhere.
    both = [
        f"{total['triangles']} US insurer",
        f"50% intervals only {_pct(total['coverage_50'])}% ({_pct(lo50)}\u2013{_pct(hi50)}%)",
        f"{total['median_error_pct_of_reserve'] * 100:+.1f}% of the reserve",
        f"ultimate {res['reference_mack_1993']['ultimate']:,.0f}",
        f"standard error {res['reference_mack_1993']['mack_se']:,.0f}",
    ]
    c95 = _pct(total["coverage_95"])
    ci95 = f"(95% CI {_pct(lo95)}\u2013{_pct(hi95)}%"
    per_doc = {
        "README.md": both + [
            f"95% intervals captured only {c95}% of actual outcomes {ci95}",
            f"{_pct(unc['q1_coverage_95'])}% coverage for the narrowest quarter, "
            f"against {_pct(unc['rest_coverage_95'])}% for the rest",
        ],
        "DESIGN.md": both + [
            f"95% intervals captured only {c95}% of the outcomes {ci95}",
            # the résumé line quotes the same figures in its own sentence
            f"95% reserve intervals captured only {c95}% of realized outcomes {ci95})",
            f"narrowest quarter of intervals covered {_pct(unc['q1_coverage_95'])}%, "
            f"against {_pct(unc['rest_coverage_95'])}% for the rest",
            f"gap: {_pct(gap_lo)} to {_pct(gap_hi)} points",
            f"wider quarters cover {_pct(q[2])}%, {_pct(q[3])}% and {_pct(q[4])}%",
        ],
    }
    for doc, quoted in per_doc.items():
        # bold markers split sentences in the source, not in the reading
        text = (ROOT / doc).read_text().replace("**", "")
        for q_ in quoted:
            assert q_ in text, f"{doc} does not quote the current result {q_!r}"
