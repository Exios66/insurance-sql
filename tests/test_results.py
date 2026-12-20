"""The committed results and the documents quoting them must match the pipeline."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from export_results import build_results, write_backtest_csv, write_methods_csv  # noqa: E402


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


def test_committed_methods_csv_is_current(warehouse, tmp_path):
    fresh = tmp_path / "methods_by_triangle.csv"
    write_methods_csv(warehouse, fresh)
    committed = (ROOT / "results" / "methods_by_triangle.csv").read_bytes()
    assert committed == fresh.read_bytes(), (
        "results/methods_by_triangle.csv is stale: run `make results` and review the diff")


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
    # M3b: the exploratory contrasts and the two yardsticks, each in its own sentence
    ex = res["exploratory_contrasts"]["contrasts"]
    rep1 = {m["method"]: m for m in res["methods"] if m["replicate"] == 1}
    bf, cc = rep1["paid_bf_odp"], rep1["paid_cc_odp"]

    def _num3(x: float) -> str:
        return f"{x:.3f}".replace("-", "\u2212")

    def _contrast(c) -> str:
        return (f"{_num3(c['d']['value'])}, 95% CI {_num3(c['d']['ci'][0])} to "
                f"{_num3(c['d']['ci'][1])}, Holm-adjusted p = {c['p_holm']:.3f}")

    e1, e2 = ex["E1"], ex["E2"]
    inc = res["incurred_scoreboard"]
    logn, normal = inc["intervals"]
    carried = next(r for r in res["point_estimates"]
                   if r["method"] == "carried" and r["lob"] == "all")
    both += [
        f"its 95% intervals caught {_pct(bf['coverage_95'])}% of outcomes and its 50% intervals "
        f"{_pct(bf['coverage_50'])}%",
        f"(paired difference per unit of premium {_contrast(e1)}), but it scored better on only "
        f"{_pct(e1['share_method_better']['value'])}% of books "
        f"({_pct(e1['share_method_better']['ci'][0])}\u2013{_pct(e1['share_method_better']['ci'][1])}%), "
        f"so by the pre-registered rule the result is {e1['wording']}",
        f"Cape Cod, with each book's own loss ratio, scored {e2['wording']} "
        f"({_contrast(e2).replace('95% CI ', '')}, better on {_pct(e2['share_method_better']['value'])}% "
        f"of books) while its 95% intervals caught only {_pct(cc['coverage_95'])}%",
        f"its 95% intervals caught {_pct(logn['coverage_95'])}% of outcomes on {logn['triangles']} books, "
        f"and {_pct(normal['coverage_95'])}% of {normal['triangles']} with a normal interval",
        f"ran over the tenth-year paid outcome on {_pct(carried['share_over'])}% of books",
    ]
    # M4, the pricing case: each figure inside the sentence that states it
    pr = res["pricing"]
    gini = {g["plan"]: g for g in pr["gini"]}
    checks = {c["predictor"]: c for c in pr["credibility"]["holdout_check"]}
    tol = pr["glm_relative_difference_below"]
    both += [
        f"ranks risk with a Gini index of {gini['minimum_bias']['gini']:.3f}, against "
        f"{gini['one_way:bonus_malus']['gini']:.3f} for bonus-malus alone and exactly "
        f"{gini['flat']['gini']:.0f} for a flat rate",
        f"to within a relative {tol:.0e}".replace("e-0", "e-"),
        f"credibility estimate had a Poisson deviance of {checks['credibility']['poisson_deviance']:.1f}, "
        f"against {checks['own_region']['poisson_deviance']:.1f} for each region's own frequency and "
        f"{checks['collective']['poisson_deviance']:.1f} for one frequency for all",
    ]
    rel = {(r["factor"], r["level"]): r for r in pr["relativities"]}
    young = rel[("driver_age", "18–20")]
    ing, amounts = pr["ingest"], pr["claim_amounts"]
    smallest = pr["credibility"]["regions_by_exposure"][0]
    readme_pricing = [
        f"{ing['policies']:,} French motor third-party liability policies",
        f"claim ×{young['one_way_relativity']:.2f} the base rate on their own but "
        f"×{young['relativity']:.2f} with the other factors fitted, as "
        f"{_pct(pr['high_bonus_malus_share']['drivers_18_20'])}% of them are rated 81 or above",
        f"give the smallest region a weight of {smallest['credibility']:.2f} on its own experience "
        f"(k = {pr['credibility']['k']:,.0f} car-years)",
        f"the {amounts['large_claims']} claims of 100,000 euros or more are "
        f"{_pct(amounts['large_claim_share'])}% of the total amount",
        f"{ing['policies_exposure_capped']:,} exposures over one year and "
        f"{ing['policies_claim_count_capped']} claim counts over four are capped, and "
        f"{ing['policies_with_claims_without_amounts']:,} policies with claims have no claim amount",
    ]
    # M5, the synthetic ledger
    led = res["ledger"]
    counts, benford = led["counts"], led["benford"]["all amounts"]["digits"][0]
    z = [a["robust_z"] for a in led["adjuster_screen"]]
    both += [
        f"{counts['transactions']:,} transactions and {counts['status_versions']:,} status versions",
        f"{100 * benford['observed_share']:.1f}% begin with a 1 against Benford's "
        f"{100 * benford['benford_share']:.1f}%",
    ]
    recurring = led["recurring_amounts"]
    # "each beginning with 1": the recurring amounts are why 1 leads so often
    assert all(f"{r['claim_amount']:e}".startswith("1") for r in recurring)
    readme_pricing += [
        f"only the {counts['claims']:,} French motor claim amounts are real",
        f"mostly because {['no', 'one', 'two', 'three', 'four', 'five'][len(recurring)]} amounts, each beginning "
        f"with 1, are shared by {sum(r['claims'] for r in recurring):,} claims between them",
    ]
    design_ledger = [
        f"keeps the {counts['claims']:,} real claim amounts that have a policy",
        f"robust z-scores run from {min(z):.2f} to {max(z):.2f}".replace("from -", "from \u2212"),
    ]
    c95 = _pct(total["coverage_95"])
    ci95 = f"(95% CI {_pct(lo95)}\u2013{_pct(hi95)}%"
    per_doc = {
        "README.md": both + readme_pricing + [
            f"95% intervals captured only {c95}% of actual outcomes {ci95}",
            f"{_pct(unc['q1_coverage_95'])}% coverage for the narrowest quarter, "
            f"against {_pct(unc['rest_coverage_95'])}% for the rest",
        ],
        "DESIGN.md": both + design_ledger + [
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
