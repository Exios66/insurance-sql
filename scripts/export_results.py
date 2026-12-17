"""Export the headline marts from the built warehouse to results/.

results/results.json is the single source for every number quoted in README.md and
DESIGN.md. It holds no timestamps, so it changes only when the results change.
"""
import csv
import json
import pathlib
import random

import duckdb

from paths import dbt_target_dir, warehouse_path

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "results"
LAGS = 10


def rows(con, sql):
    rel = con.sql(sql)
    cols = rel.columns
    return [
        {c: (round(v, 6) if isinstance(v, float) else v) for c, v in zip(cols, r)}
        for r in rel.fetchall()
    ]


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
