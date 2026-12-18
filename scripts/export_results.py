"""Export the headline marts from the built warehouse to results/.

results/results.json is the single source for every number quoted in README.md and
DESIGN.md. It holds no timestamps, so it changes only when the results change.
"""
import csv
import json
import pathlib
import random
from decimal import Decimal

import duckdb

from paths import dbt_target_dir, warehouse_path

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "results"
LAGS = 10


def _json_number(v):
    """DuckDB 2 returns some aggregates as Decimal. Counts stay integers; other
    numbers keep the six-decimal rounding results.json already uses."""
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else round(float(v), 6)
    if isinstance(v, float):
        return round(v, 6)
    return v


def rows(con, sql):
    rel = con.sql(sql)
    cols = rel.columns
    return [{c: _json_number(v) for c, v in zip(cols, r)} for r in rel.fetchall()]


EXAMPLE_COUNT = 2  # the largest scored books by net earned premium


def example_triangles(con) -> list[dict]:
    """Full triangles for the worked example: known cells, the chain-ladder projection
    of each future cell, and what was actually paid."""
    books = rows(con, f"""
        select triangle_id, company_name, lob, premium_net_total, paid_to_date,
               estimated_ultimate, actual_ultimate, estimated_reserve, actual_reserve,
               mack_se, mack_cv, reserve_p02_5, reserve_p97_5, pit
        from fct_reserve_backtest where is_scored
        order by premium_net_total desc, triangle_id limit {EXAMPLE_COUNT}""")
    for book in books:
        tid = book["triangle_id"]
        # estimated factors beside the factors the future actually produced
        book["factors"] = rows(con, f"""
            with cells as (
                select accident_year, dev_lag, paid_cumulative, is_known
                from stg_cas__triangle_cells where triangle_id = '{tid}'
            ),
            realized as (
                select a.dev_lag as from_lag,
                       sum(b.paid_cumulative) / sum(a.paid_cumulative) as realized_factor
                from cells as a
                join cells as b
                  on b.accident_year = a.accident_year and b.dev_lag = a.dev_lag + 1
                where not b.is_known
                group by a.dev_lag
            )
            select f.from_lag, f.dev_factor, r.realized_factor, f.sigma2, f.cdf_to_ultimate,
                   f.is_sigma2_extrapolated
            from int_reserving__development_factors as f
            left join realized as r on r.from_lag = f.from_lag
            where f.triangle_id = '{tid}' order by f.from_lag""")
        book["cells"] = rows(con, f"""
            with ay as (
                select * from fct_reserve_by_accident_year where triangle_id = '{tid}'
            ),
            f as (
                select from_lag, cdf_to_ultimate
                from int_reserving__development_factors where triangle_id = '{tid}'
            )
            select
                c.accident_year, c.dev_lag, c.is_known,
                c.paid_cumulative as actual_paid,
                case
                    when c.is_known then null
                    when c.dev_lag = {LAGS} then ay.ultimate
                    else ay.paid_to_date * ay.cdf_to_ultimate / f.cdf_to_ultimate
                end as projected_paid
            from stg_cas__triangle_cells as c
            join ay on ay.accident_year = c.accident_year
            left join f on f.from_lag = c.dev_lag
            where c.triangle_id = '{tid}'
            order by c.accident_year, c.dev_lag""")
    return books


BOOTSTRAP_DRAWS = 4000
BOOTSTRAP_SEED = 20071231


def _interval(values: list[float]) -> list[float]:
    """Central 95% percentile interval of bootstrap draws."""
    v = sorted(values)
    return [round(v[int(0.025 * len(v))], 6), round(v[int(0.975 * len(v)) - 1], 6)]


def uncertainty(con) -> dict:
    """Company-cluster bootstrap of the headline coverage and of the narrowest-quarter gap.

    Books from the same insurer group share claims practice and management, so they are
    not independent: we resample whole companies, with replacement. Each book keeps the
    width quarter it was given on the full data. The seed is fixed, so the interval is
    reproducible. Shocks shared by a whole line or by every book (one valuation date)
    are not captured, so this is a lower bound on the real uncertainty.
    """
    books = con.sql("""
        with ranked as (
            select company_code, pit,
                   ntile(4) over (order by width_rank) as width_quartile
            from fct_reserve_backtest where is_scored
        )
        select company_code,
               (pit between 0.025 and 0.975)::int as in_95,
               (pit between 0.25 and 0.75)::int   as in_50,
               (width_quartile = 1)::int          as is_q1
        from ranked order by company_code""").fetchall()
    by_company: dict = {}
    for company, in_95, in_50, is_q1 in books:
        c = by_company.setdefault(company, [0, 0, 0, 0, 0])  # n, in95, in50, q1 n, q1 in95
        c[0] += 1; c[1] += in_95; c[2] += in_50; c[3] += is_q1; c[4] += in_95 * is_q1
    clusters = [by_company[k] for k in sorted(by_company)]
    rng = random.Random(BOOTSTRAP_SEED)
    cov95, cov50, gap = [], [], []
    for _ in range(BOOTSTRAP_DRAWS):
        n = h95 = h50 = q1n = q1h = 0
        for c in rng.choices(clusters, k=len(clusters)):
            n += c[0]; h95 += c[1]; h50 += c[2]; q1n += c[3]; q1h += c[4]
        cov95.append(h95 / n)
        cov50.append(h50 / n)
        if q1n and n - q1n:
            gap.append(q1h / q1n - (h95 - q1h) / (n - q1n))
    q1 = [b for b in books if b[3]]
    rest = [b for b in books if not b[3]]
    return {
        "method": "company-cluster bootstrap, percentile interval",
        "draws": BOOTSTRAP_DRAWS,
        "seed": BOOTSTRAP_SEED,
        "companies": len(clusters),
        "coverage_95_ci": _interval(cov95),
        "coverage_50_ci": _interval(cov50),
        "q1_coverage_95": round(sum(b[1] for b in q1) / len(q1), 6),
        "rest_coverage_95": round(sum(b[1] for b in rest) / len(rest), 6),
        "q1_minus_rest_ci": _interval(gap),
    }


TOP_INFLUENTIAL = 5  # D is always also reported without this many books (pre-registered)


def _cluster_resamples(companies: list[int]) -> list[list[int]]:
    """The company-cluster resamples shared by every statistic of the method comparison,
    so paired statistics see the same resampled companies. Same seed and draws as M2.
    Each resample lists companies (by code), drawn with replacement."""
    clusters = sorted(set(companies))
    rng = random.Random(BOOTSTRAP_SEED)
    return [rng.choices(clusters, k=len(clusters)) for _ in range(BOOTSTRAP_DRAWS)]


def _cluster_ci(books: list[tuple[int, float]], stat, resamples: list[list[int]]) -> dict:
    """Point value and percentile 95% interval of stat over company-cluster resamples.
    books are (company_code, value) pairs; stat maps a list of values to a number. A
    company with no book in this subset contributes nothing to a resample, and a
    resample with no book at all (possible only for a tiny subset) is skipped."""
    by_company: dict = {}
    for company, value in books:
        by_company.setdefault(company, []).append(value)
    draws = []
    for companies in resamples:
        values = [v for c in companies for v in by_company.get(c, [])]
        if values:
            draws.append(stat(values))
    point = stat([v for _, v in books])
    return {"value": round(point, 6), "ci": _interval(draws), "draws": draws}


def _mean(v: list[float]) -> float:
    return sum(v) / len(v)


def _median(v: list[float]) -> float:
    s = sorted(v)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _share_positive(v: list[float]) -> float:
    return sum(1 for x in v if x > 0) / len(v)


def _wording(d_ci: list[float], s_ci: list[float]) -> str:
    """The pre-registered wording rule: D decides the direction, and the share of books
    where the bootstrap scores better must not point the other way."""
    if d_ci[0] > 0:
        return "mixed" if s_ci[1] < 0.5 else "better"
    if d_ci[1] < 0:
        return "mixed" if s_ci[0] > 0.5 else "worse"
    return "not distinguishable"


def _two_sided_p(draws: list[float]) -> float:
    """Two-sided p-value from the company-cluster resamples of D (M3b notes)."""
    b = len(draws)
    n_le = sum(d <= 0 for d in draws)
    n_ge = sum(d >= 0 for d in draws)
    return min(1.0, 2 * min((1 + n_le) / (b + 1), (1 + n_ge) / (b + 1)))


def _holm_two(p_first: float, p_second: float) -> tuple[float, float]:
    """Holm adjustment over the two exploratory contrasts, in the order given.

    The smaller raw p becomes min(1, 2·p_min). The larger becomes max(2·p_min, p_max),
    capped at 1. The notes fix this over E1 and E2 only.
    """
    if p_first <= p_second:
        p_min, p_max = p_first, p_second
        adj_min = min(1.0, 2 * p_min)
        adj_max = min(1.0, max(2 * p_min, p_max))
        return adj_min, adj_max
    adj_for_second, adj_for_first = _holm_two(p_second, p_first)
    return adj_for_first, adj_for_second


def _m3b_wording(d_value: float, holm_p: float, s_ci: list[float]) -> str:
    """E1 and E2 wording. Holm decides; the share of books must not point the other way."""
    if holm_p >= 0.05 or d_value == 0:
        return "not distinguishable"
    if d_value > 0:
        return "mixed" if s_ci[1] < 0.5 else "better"
    return "mixed" if s_ci[0] > 0.5 else "worse"


def method_comparison(con) -> dict:
    """The pre-registered primary contrast (preregistration/m3-method-comparison.md):
    Mack's interval against the ODP bootstrap's, by the interval score at 95% per unit
    of net earned premium, with company-cluster intervals."""
    rows_ = con.sql("""
        select m.triangle_id, m.company_code, m.premium_net_total, m.estimated_reserve,
               m.interval_score_95, o.interval_score_95, o2.interval_score_95,
               s.interval_score_95, m.interval_score_50, o.interval_score_50,
               m.covered_95::int, o.covered_95::int, r.n_degenerate
        from fct_method_backtest m
        join fct_method_backtest o  on o.triangle_id = m.triangle_id and o.method = 'paid_cl_odp' and o.replicate = 1
        join fct_method_backtest o2 on o2.triangle_id = m.triangle_id and o2.method = 'paid_cl_odp' and o2.replicate = 2
        join fct_method_backtest s  on s.triangle_id = m.triangle_id and s.method = 'paid_cl_odp_shifted'
        join fct_reserve_odp r      on r.triangle_id = m.triangle_id and r.replicate = 1
        where m.method = 'paid_cl_mack'
        order by m.triangle_id""").fetchall()
    resamples = _cluster_resamples([r[1] for r in rows_])

    def books(f, subset=lambda r: True):
        return [(r[1], f(r)) for r in rows_ if subset(r)]

    d = lambda r: (r[4] - r[5]) / r[2]                       # noqa: E731
    primary = _cluster_ci(books(d), _mean, resamples)
    share = _cluster_ci(books(d), _share_positive, resamples)
    top = {r[0] for r in sorted(rows_, key=lambda r: -abs(d(r)))[:TOP_INFLUENTIAL]}
    without_top = _cluster_ci(books(d, lambda r: r[0] not in top), _mean, resamples)
    replicate_2 = _mean([(r[4] - r[6]) / r[2] for r in rows_])
    wording = _wording(primary["ci"], share["ci"])
    wording_2 = _wording(_cluster_ci(books(lambda r: (r[4] - r[6]) / r[2]), _mean, resamples)["ci"],
                         _cluster_ci(books(lambda r: (r[4] - r[6]) / r[2]), _share_positive, resamples)["ci"])

    def strip(x: dict) -> dict:
        return {k: v for k, v in x.items() if k != "draws"}

    return {
        "preregistration": "preregistration/m3-method-comparison.md",
        "books": len(rows_),
        "statistic": "mean over books of (IS_Mack - IS_ODP) / net earned premium, interval score at 95%",
        "d": strip(primary),
        "share_odp_better": strip(share),
        "wording": wording,
        "d_without_top": {"books_removed": TOP_INFLUENTIAL,
                          **strip(without_top)},
        "monte_carlo": {"d_replicate_2": round(replicate_2, 6),
                        "abs_difference": round(abs(primary["value"] - replicate_2), 6),
                        "wording_replicate_2": wording_2},
        "median_d": strip(_cluster_ci(books(d), _median, resamples)),
        "d_per_reserve": strip(_cluster_ci(books(lambda r: (r[4] - r[5]) / r[3]), _mean, resamples)),
        "d_interval_score_50": strip(_cluster_ci(books(lambda r: (r[8] - r[9]) / r[2]), _mean, resamples)),
        "d_mean_shifted": strip(_cluster_ci(books(lambda r: (r[4] - r[7]) / r[2]), _mean, resamples)),
        "d_no_degenerate_draws": {
            "books": sum(1 for r in rows_ if r[12] == 0),
            **strip(_cluster_ci(books(d, lambda r: r[12] == 0), _mean, resamples))},
        "coverage_95_difference": strip(_cluster_ci(books(lambda r: r[11] - r[10]), _mean, resamples)),
    }


def _strip(stat: dict) -> dict:
    return {k: v for k, v in stat.items() if k != "draws"}


def _m3b_raw(rows: list[dict], resamples: list[list[int]]) -> dict:
    """D, the share of books where the challenger scores better, and the coverage gap.

    rows carry company_code, triangle_id, score (the challenger's interval score),
    base_score (the chain-ladder interval it is set against) and covered_delta
    (challenger coverage minus the base coverage, 1, 0 or -1).
    """
    def d_of(r: dict) -> float:
        return (r["base_score"] - r["score"]) / r["premium"]

    books = [(r["company_code"], d_of(r)) for r in rows]
    primary = _cluster_ci(books, _mean, resamples)
    share = _cluster_ci(books, _share_positive, resamples)
    if len(primary["draws"]) != BOOTSTRAP_DRAWS:
        raise RuntimeError(
            f"a contrast kept {len(primary['draws'])} resamples, not {BOOTSTRAP_DRAWS}")
    top = {r["triangle_id"] for r in sorted(rows, key=lambda r: -abs(d_of(r)))[:TOP_INFLUENTIAL]}
    without = _cluster_ci(
        [(r["company_code"], d_of(r)) for r in rows if r["triangle_id"] not in top], _mean, resamples)
    gap = _cluster_ci([(r["company_code"], r["covered_delta"]) for r in rows], _mean, resamples)
    return {"d": primary, "share": share, "p": _two_sided_p(primary["draws"]),
            "d_without_top": without, "coverage_difference": gap}


def _m3b_publish(raw: dict, holm_p: float) -> dict:
    """Round a contrast the way results.json stores it, then apply the wording rule
    to those rounded figures, so a reader of the file and the report agree."""
    holm = round(holm_p, 6)
    return {
        "d": _strip(raw["d"]),
        "share_better": _strip(raw["share"]),
        "p": round(raw["p"], 6),
        "holm_p": holm,
        "wording": _m3b_wording(raw["d"]["value"], holm, raw["share"]["ci"]),
        "d_without_top": {"books_removed": TOP_INFLUENTIAL, **_strip(raw["d_without_top"])},
        "coverage_difference": _strip(raw["coverage_difference"]),
    }


def _grouped(con, sql: str) -> dict[tuple, list[dict]]:
    rel = con.sql(sql)
    cols = rel.columns
    out: dict[tuple, list[dict]] = {}
    for record in rel.fetchall():
        row = dict(zip(cols, record))
        out.setdefault((row["method"], row["replicate"]), []).append(row)
    return out


def m3b_results(con) -> dict:
    """E1, E2 and the two separate scoreboards (preregistration/m3b-implementation-notes.md).

    The company resamples are rebuilt from the primary contrast's books. The book list
    is asserted equal to that contrast, so the resamples are the same 4,000.
    """
    primary_books = con.sql("""
        select triangle_id, company_code from fct_method_backtest
        where method = 'paid_cl_mack' order by triangle_id""").fetchall()
    m3b_books = con.sql("""
        select triangle_id, company_code from fct_m3b_backtest
        where method = 'bf' and replicate = 1 order by triangle_id""").fetchall()
    if primary_books != m3b_books:
        raise RuntimeError("E1 and E2 must run on the primary contrast's books")
    resamples = _cluster_resamples([company for _, company in primary_books])

    grouped = _grouped(con, """
        select b.triangle_id, b.company_code, b.method, b.replicate,
               b.premium_net_total as premium, b.interval_score_95 as score,
               c.interval_score_95 as base_score,
               b.covered_95::int - c.covered_95::int as covered_delta,
               p.interval_score_95 as published_score,
               b.covered_95::int - p.covered_95::int as published_covered_delta
        from fct_m3b_backtest as b
        join fct_m3b_backtest as c
          on c.triangle_id = b.triangle_id and c.replicate = b.replicate and c.method = 'cl_usable'
        left join fct_method_backtest as p
          on p.triangle_id = b.triangle_id and p.replicate = b.replicate and p.method = 'paid_cl_odp'
        where b.method <> 'cl_usable'
        order by b.method, b.replicate, b.triangle_id""")

    def matched(method: str, replicate: int) -> dict:
        return _m3b_raw(grouped[(method, replicate)], resamples)

    def against_published(method: str) -> dict:
        rows = []
        for r in grouped[(method, 1)]:
            rows.append({**r, "base_score": r["published_score"], "covered_delta": r["published_covered_delta"]})
        return _m3b_raw(rows, resamples)

    bf1, cc1 = matched("bf", 1), matched("cc", 1)
    bf2, cc2 = matched("bf", 2), matched("cc", 2)
    holm1 = _holm_two(bf1["p"], cc1["p"])
    holm2 = _holm_two(bf2["p"], cc2["p"])
    published = (against_published("bf"), against_published("cc"))
    # Reported, not decisive: its own Holm over the two published-draw contrasts.
    pub_holm = _holm_two(published[0]["p"], published[1]["p"])

    def one(raw: dict, holm_p: float, replicate_raw: dict | None, replicate_holm: float | None,
            published_raw: dict | None, published_holm: float | None) -> dict:
        out = _m3b_publish(raw, holm_p)
        if replicate_raw is not None:
            rep = _m3b_publish(replicate_raw, replicate_holm)
            out["monte_carlo"] = {
                "d_replicate_2": rep["d"]["value"],
                "wording_replicate_2": rep["wording"],
                "wording_changed": rep["wording"] != out["wording"],
            }
        if published_raw is not None:
            pub = _m3b_publish(published_raw, published_holm)
            out["against_published"] = {
                "d": pub["d"], "share_better": pub["share_better"], "p": pub["p"],
                "holm_p": pub["holm_p"], "wording": pub["wording"],
                "wording_differs": pub["wording"] != out["wording"],
                "coverage_difference": pub["coverage_difference"],
            }
        return out

    contrasts = {
        "bf": one(bf1, holm1[0], bf2, holm2[0], published[0], pub_holm[0]),
        "cc": one(cc1, holm1[1], cc2, holm2[1], published[1], pub_holm[1]),
    }
    sensitivities = {}
    for method in ("bf_single_lr", "bf_mature_sigma", "cc_decay_1"):
        raw = matched(method, 1)
        published_one = _m3b_publish(raw, raw["p"])
        sensitivities[method] = {
            "d": published_one["d"],
            "share_better": published_one["share_better"],
            "coverage_difference": published_one["coverage_difference"],
        }

    incurred_books = _grouped(con, """
        select interval_shape as method, 1 as replicate, company_code, covered_95::int as covered_95,
               error_per_premium
        from fct_incurred_backtest""")
    incurred = {}
    for shape in ("lognormal", "normal"):
        books = incurred_books[(shape, 1)]
        coverage = _cluster_ci([(r["company_code"], r["covered_95"]) for r in books], _mean, resamples)
        median_error = _cluster_ci(
            [(r["company_code"], r["error_per_premium"]) for r in books], _median, resamples)
        incurred[shape] = {"books": len(books), "coverage_95": _strip(coverage),
                           "median_error_per_premium": _strip(median_error)}

    carried_rows = con.sql("""
        select company_code, carried_reserve, carried_error_vs_incurred, carried_error_vs_paid,
               chain_ladder_error_vs_paid
        from fct_carried_backtest""").fetchall()

    def _median_and_share(index: int, positive_means: str) -> dict:
        values = [(r[0], r[index]) for r in carried_rows]
        flags = [(r[0], 1.0 if r[index] > 0 else 0.0) for r in carried_rows]
        absolute = [(r[0], abs(r[index])) for r in carried_rows]
        return {
            "median_error_per_premium": _strip(_cluster_ci(values, _median, resamples)),
            "median_absolute_error_per_premium": _strip(_cluster_ci(absolute, _median, resamples)),
            positive_means: _strip(_cluster_ci(flags, _mean, resamples)),
        }

    point_rows = con.sql("""
        select method, company_code, error_per_chain_ladder_reserve,
               case when estimate > actual_reserve then 1.0 else 0.0 end as above
        from fct_point_method_backtest""").fetchall()
    point = {}
    for method in ("bf_point", "cc_point"):
        subset = [r for r in point_rows if r[0] == method]
        point[method] = {
            "median_error_per_chain_ladder_reserve": _strip(_cluster_ci(
                [(r[1], float(r[2])) for r in subset], _median, resamples)),
            "share_above_outcome": _strip(_cluster_ci(
                [(r[1], float(r[3])) for r in subset], _mean, resamples)),
        }

    return {
        "notes": "preregistration/m3b-implementation-notes.md",
        "books": len(primary_books),
        "companies": len({company for _, company in primary_books}),
        "contrasts": contrasts,
        "sensitivities": sensitivities,
        "methods": rows(con, """
            select method, replicate, triangles, coverage_95, coverage_50, share_above_95,
                   share_below_95, mean_interval_score_95, ran_out, ran_out_covered_95
            from mart_m3b_methods order by method, replicate"""),
        "draws": rows(con, """
            select
                count(*) as books,
                count(*) filter (where n_nonpositive_factor > 0) as books_with_nonpositive_factor,
                sum(n_nonpositive_factor) as nonpositive_factor_draws,
                sum(n_share_paid_above_2) as draws_with_share_paid_above_2,
                max(last_candidate) as max_last_candidate
            from fct_reserve_methods
            where method = 'cl_usable' and replicate = 1
              and triangle_id in (select triangle_id from fct_reserve_backtest where is_scored)""")[0],
        "sigma_by_line": rows(con, """
            select lob, any_value(sigma) as sigma, any_value(sigma_mature) as sigma_mature,
                   any_value(uses_pooled_sigma) as uses_pooled_sigma
            from int_bf__apriori group by lob order by lob"""),
        "incurred": {
            # The notes' 79: scored books with a negative bulk reserve in a cell known at
            # the 2007 valuation. Later cells are not part of that count.
            "negative_bulk_books": _json_number(con.sql("""
                select count(distinct s.triangle_id)
                from stg_cas__triangle_cells s
                join fct_reserve_backtest b
                  on b.triangle_id = s.triangle_id and b.is_scored
                where s.bulk_ibnr_reserve < 0 and s.is_known""").fetchall()[0][0]),
            "by_shape": rows(con, """
                select interval_shape, triangles, coverage_95, coverage_50, share_above_95,
                       share_below_95, median_error_per_premium
                from mart_incurred_backtest order by interval_shape"""),
            **incurred,
        },
        "carried": {
            "books": len(carried_rows),
            "nonpositive": sum(1 for r in carried_rows if r[1] <= 0),
            "against_incurred": _median_and_share(2, "share_over_reserved"),
            "against_paid": _median_and_share(3, "share_above_outcome"),
            "chain_ladder_against_paid": _median_and_share(4, "share_above_outcome"),
        },
        "point": point,
    }


def dbt_test_counts() -> dict:
    """Count the tests defined in the dbt project, from the manifest of the last build."""
    manifest = json.loads((dbt_target_dir() / "manifest.json").read_text())
    data = sum(1 for n in manifest["nodes"].values() if n["resource_type"] == "test")
    return {"data_tests": data, "unit_tests": len(manifest.get("unit_tests", {}))}


def build_results(con) -> dict:
    with (ROOT / "data" / "manifest.csv").open(newline="") as f:
        data = {r["name"]: r["sha256"] for r in csv.DictReader(f)}
    return {
        "valuation_year": 2007,
        "data_sha256": data,
        "reference_mack_1993": rows(con, """
            select ultimate, reserve, mack_se from fct_reserve_estimate
            where triangle_id = 'reference:genins'""")[0],
        "quality_funnel": rows(con, "select step, rule, triangles from mart_quality__funnel order by step"),
        "backtest_by_lob": rows(con, """
            select lob, lob_name, triangles, coverage_95, coverage_50, share_above_95,
                   share_below_95, median_error_pct_of_premium, median_error_pct_of_reserve,
                   median_mack_cv
            from mart_backtest__by_lob order by is_total, lob"""),
        "uncertainty": uncertainty(con),
        "sensitivity": rows(con, "select * from mart_backtest__sensitivity order by check_order"),
        "by_interval_width": rows(con, "from mart_backtest__by_interval_width order by width_quartile"),
        "example_triangles": example_triangles(con),
        "pit_deciles": rows(con, "select decile, triangles from mart_backtest__pit_deciles order by decile"),
        "methods": rows(con, """
            select method, replicate, triangles, coverage_95, coverage_50, share_above_95,
                   share_below_95, mean_interval_score_95, mean_interval_score_50,
                   ran_out, ran_out_covered_95
            from mart_method_comparison order by method, replicate"""),
        "method_comparison": method_comparison(con),
        "m3b": m3b_results(con),
        "bootstrap": rows(con, """
            select count(*) as books, sum(n_draws) as kept_draws,
                   count(*) filter (where n_degenerate > 0) as books_with_degenerate_draws,
                   max(degenerate_share) as max_degenerate_share,
                   median(phi) as median_phi
            from fct_reserve_odp where replicate = 1 and triangle_id <> 'reference:genins'""")[0],
        "reference_odp": rows(con, """
            select mean_reserve, sd_reserve, sd_parameter_reserve, reserve_p02_5, reserve_p97_5
            from fct_reserve_odp where triangle_id = 'reference:genins' and replicate = 1""")[0],
        "dbt_tests": dbt_test_counts(),
    }


def write_backtest_csv(con, path: pathlib.Path) -> None:
    """Per-book results, rounded in SQL so the file is stable across runs."""
    con.sql(f"""
        copy (
            select triangle_id, company_name, lob, premium_net_total, paid_to_date,
                   round(estimated_reserve, 2) as estimated_reserve, actual_reserve,
                   round(mack_se, 2) as mack_se, round(reserve_p02_5, 2) as reserve_p02_5,
                   round(reserve_p97_5, 2) as reserve_p97_5, round(pit, 6) as pit,
                   flag_mostly_monotone_paid, width_rank
            from fct_reserve_backtest where is_scored order by triangle_id
        ) to '{str(path).replace("'", "''")}' (header)
    """)


def main() -> None:
    con = duckdb.connect(str(warehouse_path()), read_only=True)
    OUT.mkdir(exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(build_results(con), indent=2) + "\n")
    write_backtest_csv(con, OUT / "backtest_by_triangle.csv")
    print(f"wrote {OUT / 'results.json'} and {OUT / 'backtest_by_triangle.csv'}")


if __name__ == "__main__":
    main()
