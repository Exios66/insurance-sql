"""Build the published report, docs/index.html, from the pipeline's outputs.

Inputs: results/results.json, results/backtest_by_triangle.csv and the dbt model files
(shown verbatim, before dbt fills in ref() and var()). Output: one HTML page with its CSS,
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

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from export_results import _m3b_wording  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
ASSETS = ROOT / "report"
RESULTS = ROOT / "results"
OUT = ROOT / "docs" / "index.html"
FONTS = ASSETS / "fonts"
MODELS = ROOT / "dbt" / "models"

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


def sql_block(title: str, note: str, files: list[str]) -> str:
    parts = [f'<details class="sql"><summary>{title}</summary>',
             f'<p class="sql-note">{note}</p>']
    for rel in files:
        path = MODELS / rel
        name = path.name
        parts.append(f'<p class="sql-note"><a href="{REPO}/blob/main/dbt/models/{rel}"><code>{name}</code></a>, '
                     'as written: dbt fills in each <code>ref()</code> and <code>var()</code> before DuckDB runs it</p>')
        parts.append(f'<pre class="code"><code>{highlight(path.read_text().rstrip())}</code></pre>')
    parts.append("</details>")
    return "\n".join(parts)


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
    "paid_cl_odp": "ODP bootstrap",
    "paid_cl_odp_shifted": "Bootstrap, centred",
}


def check(condition: bool, sentence: str) -> None:
    if not condition:
        raise AssertionError(f"narrative guard failed, the page would claim: {sentence}")


_M3B_LABELS = {
    "cl_usable": "Chain-ladder, usable draws",
    "bf": "Bornhuetter–Ferguson",
    "cc": "Cape Cod",
    "bf_single_lr": "Bornhuetter–Ferguson, one loss ratio",
    "bf_mature_sigma": "Bornhuetter–Ferguson, mature-year σ",
    "cc_decay_1": "Cape Cod, decay 1",
}


def _phrase(wording: str, base: str) -> str:
    if wording == "better":
        return f"scores better than the {base}"
    if wording == "worse":
        return f"scores worse than the {base}"
    if wording == "mixed":
        return "is mixed: the average and the typical book disagree"
    if wording == "not distinguishable":
        return f"is not distinguishable from the {base}"
    raise RuntimeError(f"unknown M3b wording {wording}")


def _p_value(p: float) -> str:
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def _points(x: float) -> str:
    return f"{100 * x:+.1f}".replace("-", "\u2212")


def _rep2_note(bf: dict, cc: dict) -> str:
    """Which pre-registered wordings a second set of random numbers would change."""
    changed = []
    for label, contrast in (("Bornhuetter–Ferguson", bf), ("Cape Cod", cc)):
        if contrast["monte_carlo"]["wording_changed"]:
            changed.append(f"{label}'s wording to {contrast['monte_carlo']['wording_replicate_2']}")
    if not changed:
        return "leaves both wordings unchanged."
    joined = changed[0] if len(changed) == 1 else f"{changed[0]} and {changed[1]}"
    return f"changes {joined}."


def _m3b_table(methods: list[dict], names: list[str]) -> str:
    order = {name: i for i, name in enumerate(names)}
    rows = sorted((m for m in methods if m["replicate"] == 1 and m["method"] in order),
                  key=lambda m: order[m["method"]])
    body = "\n".join(
        f"<tr><td>{html.escape(_M3B_LABELS[m['method']])}</td>"
        f"<td class=\"num\">{m['triangles']}</td>"
        f"<td class=\"num\">{pct(m['coverage_95'])}</td>"
        f"<td class=\"num\">{pct(m['coverage_50'])}</td>"
        f"<td class=\"num\">{m['mean_interval_score_95']:.2f}</td></tr>"
        for m in rows)
    return (
        '<div class="table-scroll" tabindex="0" role="region" '
        'aria-label="Coverage and interval score of the premium-anchored methods">'
        '<table class="metrics"><thead><tr><th>Method</th><th class="num">Books</th>'
        '<th class="num">In 95% interval</th><th class="num">In 50% interval</th>'
        '<th class="num">Mean interval score</th></tr></thead>'
        f"<tbody>\n{body}\n</tbody></table></div>")


def _m3b_page(m3b: dict, ci) -> dict:
    """Sentences for the M3b section. Each verdict is the pre-registered wording, so the
    page cannot say "better" when Holm says otherwise."""
    bf, cc = m3b["contrasts"]["bf"], m3b["contrasts"]["cc"]
    matched = "matched chain-ladder bootstrap"
    published = "published chain-ladder bootstrap"
    by_shape = {r["interval_shape"]: r for r in m3b["incurred"]["by_shape"]}
    logn, norm = by_shape["lognormal"], by_shape["normal"]
    oth = next(r for r in m3b["sigma_by_line"] if r["lob"] == "othliab")
    carried, draws = m3b["carried"], m3b["draws"]
    pub_differs = bf["against_published"]["wording_differs"] or cc["against_published"]["wording_differs"]
    return {
        "bf_phrase": _phrase(bf["wording"], matched),
        "cc_phrase": _phrase(cc["wording"], matched),
        "bf_holm": _p_value(bf["holm_p"]), "cc_holm": _p_value(cc["holm_p"]),
        # Three decimals: Cape Cod's lower bound is 0.001, which two decimals would print as 0.00.
        "bf_d": ci(bf["d"], 3), "cc_d": ci(cc["d"], 3),
        "bf_share": pct(bf["share_better"]["value"]),
        "cc_share": pct(cc["share_better"]["value"]),
        "bf_d_without": ci(bf["d_without_top"], 3),
        "cc_d_without": ci(cc["d_without_top"], 3),
        "bf_pub_phrase": _phrase(bf["against_published"]["wording"], published),
        "cc_pub_phrase": _phrase(cc["against_published"]["wording"], published),
        "pub_wording_note": (
            "That wording differs from the matched comparison." if pub_differs
            else "That wording matches the matched comparison."),
        "rep2_note": _rep2_note(bf, cc),
        "bf_rep2": f"{bf['monte_carlo']['d_replicate_2']:.2f}".replace("-", "−"),
        "cc_rep2": f"{cc['monte_carlo']['d_replicate_2']:.2f}".replace("-", "−"),
        "m3b_table": _m3b_table(m3b["methods"], ["cl_usable", "bf", "cc"]),
        "m3b_sensitivity_table": _m3b_table(
            m3b["methods"], ["bf_single_lr", "bf_mature_sigma", "cc_decay_1"]),
        "n_nonpos_books": int(draws["books_with_nonpositive_factor"]),
        "n_nonpos_draws": f"{int(draws['nonpositive_factor_draws']):,}",
        "n_share_above_2": f"{int(draws['draws_with_share_paid_above_2']):,}",
        "max_candidate": f"{int(draws['max_last_candidate']):,}",
        "sigma_othliab": f"{oth['sigma']:.2f}",
        "shift_othliab": pct(math.exp(oth["sigma"] ** 2 / 2) - 1),
        "n_inc_normal": norm["triangles"], "n_inc_log": logn["triangles"],
        "inc_log_cov95": pct(logn["coverage_95"]), "inc_log_cov50": pct(logn["coverage_50"]),
        "inc_log_cov_lo": f"{100 * m3b['incurred']['lognormal']['coverage_95']['ci'][0]:.0f}",
        "inc_log_cov_hi": pct(m3b["incurred"]["lognormal"]["coverage_95"]["ci"][1]),
        "inc_norm_cov95": pct(norm["coverage_95"]), "inc_norm_cov50": pct(norm["coverage_50"]),
        "inc_norm_cov_lo": f"{100 * m3b['incurred']['normal']['coverage_95']['ci'][0]:.0f}",
        "inc_norm_cov_hi": pct(m3b["incurred"]["normal"]["coverage_95"]["ci"][1]),
        "inc_log_above": pct(logn["share_above_95"]), "inc_log_below": pct(logn["share_below_95"]),
        "inc_norm_above": pct(norm["share_above_95"]), "inc_norm_below": pct(norm["share_below_95"]),
        "inc_log_med": signed_pct(logn["median_error_per_premium"]),
        "inc_norm_med": signed_pct(norm["median_error_per_premium"]),
        "n_neg_bulk": m3b["incurred"]["negative_bulk_books"],
        "carried_med_inc": signed_pct(carried["against_incurred"]["median_error_per_premium"]["value"]),
        "carried_abs_inc": pct(carried["against_incurred"]["median_absolute_error_per_premium"]["value"], 1),
        "carried_over": pct(carried["against_incurred"]["share_over_reserved"]["value"]),
        "carried_over_lo": f"{100 * carried['against_incurred']['share_over_reserved']['ci'][0]:.0f}",
        "carried_over_hi": pct(carried["against_incurred"]["share_over_reserved"]["ci"][1]),
        "carried_med_paid": signed_pct(carried["against_paid"]["median_error_per_premium"]["value"]),
        "carried_abs_paid": pct(carried["against_paid"]["median_absolute_error_per_premium"]["value"], 1),
        "carried_above_paid": pct(carried["against_paid"]["share_above_outcome"]["value"]),
        "carried_above_lo": f"{100 * carried['against_paid']['share_above_outcome']['ci'][0]:.0f}",
        "carried_above_hi": pct(carried["against_paid"]["share_above_outcome"]["ci"][1]),
        "cl_med_paid": signed_pct(carried["chain_ladder_against_paid"]["median_error_per_premium"]["value"]),
        "cl_abs_paid": pct(carried["chain_ladder_against_paid"]["median_absolute_error_per_premium"]["value"], 1),
        "n_carried_nonpos": carried["nonpositive"],
        "bf_point_med": signed_pct(m3b["point"]["bf_point"]["median_error_per_chain_ladder_reserve"]["value"]),
        "cc_point_med": signed_pct(m3b["point"]["cc_point"]["median_error_per_chain_ladder_reserve"]["value"]),
        "bf_point_above": pct(m3b["point"]["bf_point"]["share_above_outcome"]["value"]),
        "cc_point_above": pct(m3b["point"]["cc_point"]["share_above_outcome"]["value"]),
        "bf_cov95": pct(next(r["coverage_95"] for r in m3b["methods"]
                             if r["method"] == "bf" and r["replicate"] == 1)),
        "cc_cov95": pct(next(r["coverage_95"] for r in m3b["methods"]
                             if r["method"] == "cc" and r["replicate"] == 1)),
        "bf_cov_diff": _points(bf["coverage_difference"]["value"]),
        "bf_cov_diff_lo": _points(bf["coverage_difference"]["ci"][0]),
        "bf_cov_diff_hi": _points(bf["coverage_difference"]["ci"][1]),
        "cc_cov_diff": _points(cc["coverage_difference"]["value"]),
        "cc_cov_diff_lo": _points(cc["coverage_difference"]["ci"][0]),
        "cc_cov_diff_hi": _points(cc["coverage_difference"]["ci"][1]),
        "sql_m3b": sql_block(
            "The dbt models: the a priori, and the score",
            "The loss ratio leaves the company out. The score joins those intervals to the outcome; it does not refit them.",
            ["intermediate/int_bf__apriori.sql", "marts/reserving/fct_m3b_backtest.sql"]),
    }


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

    # chapter 9 continued: Bornhuetter-Ferguson, Cape Cod, incurred and the carried reserve
    m3b = res["m3b"]
    bf, cc = m3b["contrasts"]["bf"], m3b["contrasts"]["cc"]
    for name, contrast in (("Bornhuetter–Ferguson", bf), ("Cape Cod", cc)):
        check(contrast["wording"] == _m3b_wording(
            contrast["d"]["value"], contrast["holm_p"], contrast["share_better"]["ci"]),
              f"{name}'s wording is the pre-registered Holm rule")
        pub = contrast["against_published"]
        check(pub["wording"] == _m3b_wording(pub["d"]["value"], pub["holm_p"], pub["share_better"]["ci"]),
              f"{name}'s published-draw wording is the same rule")
    check(m3b["companies"] == unc["companies"] and m3b["books"] == total["triangles"],
          "E1 and E2 use the primary contrast's books and insurer groups")
    check(all(m["triangles"] == total["triangles"] for m in m3b["methods"] if m["replicate"] == 1
              and m["method"] in ("cl_usable", "bf", "cc")),
          "the matched chain-ladder, Bornhuetter–Ferguson and Cape Cod are scored on every book")
    inc = {r["interval_shape"]: r for r in m3b["incurred"]["by_shape"]}
    check(inc["lognormal"]["triangles"] < inc["normal"]["triangles"] <= total["triangles"],
          "the lognormal incurred interval drops books, and every headline has both counts")
    check(m3b["carried"]["books"] == total["triangles"],
          "the carried reserve is scored on the same books")
    check(cc["wording"] != "better" or round(cc["d"]["ci"][0], 3) > 0,
          "a better wording is not printed with an interval that rounds onto zero")
    check(bf["wording"] != "better" or round(bf["d"]["ci"][0], 3) > 0,
          "a better wording is not printed with an interval that rounds onto zero")

    def ci(x: dict, d: int = 2) -> str:
        lo, hi = x["ci"]
        return f"{x['value']:.{d}f} ({lo:.{d}f} to {hi:.{d}f})".replace("-", "\u2212")

    sens_rows = "\n".join(
        f"<tr><td>{html.escape(r['subset'])}</td><td class=\"num\">{r['triangles']}</td>"
        f"<td class=\"num\">{pct(r['coverage_95'])}</td><td class=\"num\">{pct(r['coverage_50'])}</td></tr>"
        for r in res["sensitivity"])
    sensitivity_table = (
        '<div class="table-scroll" tabindex="0" role="region" aria-label="Sensitivity of coverage to the subset of books">'
        '<table class="metrics"><thead><tr><th>Books</th><th class="num">Count</th>'
        '<th class="num">In 95% interval</th><th class="num">In 50% interval</th></tr></thead>'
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
        "m3b_url": f"{REPO}/blob/main/preregistration/m3b-implementation-notes.md",
        **_m3b_page(m3b, ci),
        "sql_bootstrap": sql_block(
            "The dbt model: bootstrap pseudo-triangles",
            "Each known cell draws a residual with an MD5-keyed uniform, the pseudo-data are cumulated, and the factors are refitted, for every book, replicate and draw at once.",
            ["intermediate/int_bootstrap__draw_factors.sql"]),
        "data_sha_short": res["data_sha256"]["clrd2025"][:12],
        "sql_quality": sql_block(
            "The dbt model: data-quality rules",
            "Each rule is a boolean column, so the funnel above is a set of counts over this table.",
            ["intermediate/int_quality__triangle_rules.sql"]),
        "sql_factors": sql_block(
            "The dbt model: development factors and Mack's sigma",
            "Volume-weighted factors, the variance parameter for each age, Mack's extrapolation for the last one, and the cumulative factor to ultimate as a window product.",
            ["intermediate/int_reserving__development_factors.sql"]),
        "sql_mack": sql_block(
            "The dbt model: reserves and Mack standard errors",
            "Per accident year, then per book with the covariance between years that share estimated factors.",
            ["marts/reserving/fct_reserve_by_accident_year.sql", "marts/reserving/fct_reserve_estimate.sql"]),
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
        "examples": res["example_triangles"],
        "valuationYear": res["valuation_year"],
    }


def fill(template: str, ctx: dict) -> str:
    for k, v in ctx.items():
        template = template.replace("[[" + k + "]]", str(v))
    if "[[" in template:
        start = template.index("[[")
        raise KeyError(f"unfilled placeholder near: {template[start:start + 40]}")
    return template


def render() -> str:
    res, books = load()
    page = fill((ASSETS / "page.html").read_text(), context(res))
    data_js = "window.CASE_DATA = " + json.dumps(payload(res, books), separators=(",", ":")) + ";"
    page = page.replace("/*__STYLE__*/", (ASSETS / "style.css").read_text())
    page = page.replace("/*__DATA__*/", data_js.replace("</", "<\\/"))
    page = page.replace("/*__CHARTS__*/", (ASSETS / "charts.js").read_text())
    return page


def main() -> int:
    page = render()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page)
    (OUT.parent / ".nojekyll").touch()
    fonts = OUT.parent / "fonts"
    if fonts.exists():
        shutil.rmtree(fonts)
    shutil.copytree(FONTS, fonts)
    print(f"wrote {OUT.relative_to(ROOT)} ({len(page) / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
