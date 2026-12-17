"""The committed results and the documents quoting them must match the pipeline."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from export_results import build_results  # noqa: E402


def test_committed_results_are_current(warehouse):
    committed = json.loads((ROOT / "results" / "results.json").read_text())
    assert committed == json.loads(json.dumps(build_results(warehouse))), (
        "results/results.json is stale: run `make results` and review the diff")


def test_headline_quoted_in_docs():
    res = json.loads((ROOT / "results" / "results.json").read_text())
    total = next(r for r in res["backtest_by_lob"] if r["lob"] == "all")
    quoted = [
        f"{total['triangles']}",
        f"{round(total['coverage_95'] * 100)}%",
        f"{round(total['coverage_50'] * 100)}%",
        "{:.0f}–{:.0f}%".format(*(100 * v for v in res["uncertainty"]["coverage_95_ci"])),
        f"{total['median_error_pct_of_reserve'] * 100:+.1f}%",
        f"{res['reference_mack_1993']['ultimate']:,.0f}",
        f"{res['reference_mack_1993']['mack_se']:,.0f}",
    ]
    for doc in ("README.md", "DESIGN.md"):
        text = (ROOT / doc).read_text()
        for q in quoted:
            assert q in text, f"{doc} does not quote the current result {q}"
