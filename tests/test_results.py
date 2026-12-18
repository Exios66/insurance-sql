"""The committed results and the documents quoting them must match the pipeline."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from export_results import TOP_INFLUENTIAL, build_results, write_backtest_csv  # noqa: E402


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
    # the pre-registered method comparison, each figure in the sentence that states it
    mc = res["method_comparison"]
    odp = next(m for m in res["methods"] if m["method"] == "paid_cl_odp" and m["replicate"] == 1)
    cd, d, sb = mc["coverage_95_difference"], mc["d"], mc["share_odp_better"]

    def _num(x: float) -> str:
        return f"{x:.2f}".replace("-", "\u2212")

    both += [
        f"Its 95% intervals caught {_pct(odp['coverage_95'])}% of outcomes "
        f"({100 * cd['value']:+.1f} points over Mack, 95% CI {100 * cd['ci'][0]:+.1f} to {100 * cd['ci'][1]:+.1f}), "
        f"and its 50% intervals {_pct(odp['coverage_50'])}%",
        f"the two are {mc['wording']}: the paired difference per unit of premium was "
        f"{_num(d['value'])} ({_num(d['ci'][0])} to {_num(d['ci'][1])}), and the bootstrap scored better on "
        f"{_pct(sb['value'])}% of books ({_pct(sb['ci'][0])}\u2013{_pct(sb['ci'][1])}%)",
    ]
    # M3b: each verdict, coverage difference, incurred shape and carried share in its sentence
    m3b = res["m3b"]
    bf, cc = m3b["contrasts"]["bf"], m3b["contrasts"]["cc"]
    methods = {(m["method"], m["replicate"]): m for m in m3b["methods"]}
    incurred = {r["interval_shape"]: r for r in m3b["incurred"]["by_shape"]}

    def _span(x: dict, d: int = 3) -> str:
        return f"{x['value']:.{d}f} ({x['ci'][0]:.{d}f} to {x['ci'][1]:.{d}f})".replace("-", "\u2212")

    def _pts(x: dict) -> str:
        def signed(v: float) -> str:
            return f"{100 * v:+.1f}".replace("-", "\u2212")

        return (
            f"{signed(x['value'])} points against the matched chain-ladder "
            f"(95% CI {signed(x['ci'][0])} to {signed(x['ci'][1])})"
        )

    def _cov_ci(shape: str) -> str:
        row, band = incurred[shape], m3b["incurred"][shape]["coverage_95"]
        return (
            f"{_pct(row['coverage_95'])}% of {row['triangles']} books "
            f"(95% CI {_pct(band['ci'][0])}\u2013{_pct(band['ci'][1])}%)"
        )

    n_top = "five" if TOP_INFLUENTIAL == 5 else str(TOP_INFLUENTIAL)
    carried = m3b["carried"]["against_incurred"]["share_over_reserved"]
    both += [
        f"Bornhuetter–Ferguson is {bf['wording']}: the paired difference per unit of premium was {_span(bf['d'])}, "
        f"Holm-adjusted p {bf['holm_p']:.3f}, and it scored better on {_pct(bf['share_better']['value'])}% of books "
        f"({_pct(bf['share_better']['ci'][0])}\u2013{_pct(bf['share_better']['ci'][1])}%)",
        f"Bornhuetter–Ferguson's 95% intervals covered {_pct(methods[('bf', 1)]['coverage_95'])}%, "
        f"a difference of {_pts(bf['coverage_difference'])}",
        f"Cape Cod's difference was {_span(cc['d'])}, Holm-adjusted p {cc['holm_p']:.3f}, "
        f"and it scored better on {_pct(cc['share_better']['value'])}% of books "
        f"({_pct(cc['share_better']['ci'][0])}\u2013{_pct(cc['share_better']['ci'][1])}%), "
        f"so the pre-registered rule calls it {cc['wording']}",
        f"Cape Cod's 95% intervals covered {_pct(methods[('cc', 1)]['coverage_95'])}%, "
        f"a difference of {_pts(cc['coverage_difference'])}",
        f"Without the {n_top} most influential books Cape Cod's difference is {_span(cc['d_without_top'])}",
        "a second run of the random numbers changes Cape Cod's wording to "
        f"{cc['monte_carlo']['wording_replicate_2']}",
        f"A lognormal interval covered {_cov_ci('lognormal')}",
        f"a normal interval covered {_cov_ci('normal')}",
        "above their own lag-10 incurred on "
        f"{_pct(carried['value'])}% of books ({_pct(carried['ci'][0])}\u2013{_pct(carried['ci'][1])}%)",
    ]
    assert cc["monte_carlo"]["wording_changed"], "the Cape Cod sentence is only true when the wording changes"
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
