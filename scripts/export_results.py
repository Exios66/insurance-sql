"""Export the headline marts from the built warehouse to results/.

results/results.json is the single source for every number quoted in README.md and
DESIGN.md. It holds no timestamps, so it changes only when the results change.
"""
import csv
import datetime
import hashlib
import json
import pathlib
import random

import duckdb

from paths import dbt_target_dir, raw_dir, warehouse_path

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "results"
LAGS = 10


def _plain(v):
    """A value as JSON holds it: floats to six places, dates as ISO strings."""
    if isinstance(v, float):
        return round(v, 6)
    if isinstance(v, datetime.date):
        return v.isoformat()
    return v


def rows(con, sql):
    rel = con.sql(sql)
    cols = rel.columns
    return [{c: _plain(v) for c, v in zip(cols, r)} for r in rel.fetchall()]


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


# The exploratory contrasts of M3b (preregistration, "Exploratory contrasts"): each paid
# method against CL-ODP, by the same D statistic, Holm-adjusted across the two.
EXPLORATORY = {"E1": "paid_bf_odp", "E2": "paid_cc_odp"}
SENSITIVITIES = {"paid_bf_odp_line_lr": "E1", "paid_cc_odp_decay1": "E2"}
ALPHA = 0.05


def _p_value(draws: list[float]) -> float:
    """Two-sided p-value of D from its cluster-bootstrap draws, as pre-registered:
    2 min((1 + #{D* <= 0}) / (B + 1), (1 + #{D* >= 0}) / (B + 1)), capped at 1."""
    b = len(draws)
    low = (1 + sum(1 for x in draws if x <= 0)) / (b + 1)
    high = (1 + sum(1 for x in draws if x >= 0)) / (b + 1)
    return min(1.0, 2 * min(low, high))


def _holm(p: dict[str, float]) -> dict[str, float]:
    """Holm step-down adjustment: the k-th smallest of m p-values is multiplied by
    m - k + 1, kept at least as large as the one before, and capped at 1."""
    out, running = {}, 0.0
    m = len(p)
    for k, (name, value) in enumerate(sorted(p.items(), key=lambda kv: (kv[1], kv[0]))):
        running = max(running, min(1.0, (m - k) * value))
        out[name] = running
    return out


def _exploratory_wording(d: float, p_holm: float, s_ci: list[float]) -> str:
    """A direction only if the Holm-adjusted p-value is below 0.05 and the share of books
    where the method scores better does not point the other way; otherwise mixed or not
    distinguishable, as for the primary contrast."""
    if p_holm >= ALPHA:
        return "not distinguishable"
    if d > 0:
        return "mixed" if s_ci[1] < 0.5 else "better"
    return "mixed" if s_ci[0] > 0.5 else "worse"


def exploratory_contrasts(con) -> dict:
    """E1 (Bornhuetter-Ferguson) and E2 (Cape Cod) against CL-ODP on the scored books:
    d_b = (IS_CL-ODP - IS_method) / premium, so a positive D means the method scores
    better. Same company-cluster resamples as the primary contrast."""
    scores: dict = {}
    for tid, company, premium, method, rep, is95, is50, cov95 in con.sql("""
            select triangle_id, company_code, premium_net_total, method, replicate,
                   interval_score_95, interval_score_50, covered_95::int
            from fct_method_backtest
            where method in ('paid_cl_odp', 'paid_bf_odp', 'paid_cc_odp',
                             'paid_bf_odp_line_lr', 'paid_cc_odp_decay1')
            order by triangle_id""").fetchall():
        scores[(method, rep, tid)] = (company, premium, is95, is50, cov95)
    books = sorted({tid for (_, _, tid) in scores})
    company = {tid: scores[("paid_cl_odp", 1, tid)][0] for tid in books}
    resamples = _cluster_resamples([company[t] for t in books])

    def paired(method, rep=1, field=2):
        base = [scores[("paid_cl_odp", rep, t)] for t in books]
        other = [scores[(method, rep, t)] for t in books]
        if field == 4:      # coverage: method minus CL-ODP
            return [(company[t], o[4] - b[4]) for t, b, o in zip(books, base, other)]
        return [(company[t], (b[field] - o[field]) / b[1]) for t, b, o in zip(books, base, other)]

    def strip(x: dict) -> dict:
        return {k: v for k, v in x.items() if k != "draws"}

    def contrast(method, rep):
        d = _cluster_ci(paired(method, rep), _mean, resamples)
        share = _cluster_ci(paired(method, rep), _share_positive, resamples)
        return d, share, _p_value(d["draws"])

    out = {"against": "paid_cl_odp", "books": len(books), "alpha": ALPHA,
           "statistic": "mean over books of (IS_CL-ODP - IS_method) / net earned premium, interval score at 95%",
           "contrasts": {}, "sensitivities": {}}
    reps = {rep: {label: contrast(method, rep) for label, method in EXPLORATORY.items()} for rep in (1, 2)}
    holm = {rep: _holm({label: r[2] for label, r in reps[rep].items()}) for rep in (1, 2)}
    for label, method in EXPLORATORY.items():
        (d, share, p), (d2, share2, _) = reps[1][label], reps[2][label]
        values = paired(method)
        top = {t for t, _ in sorted(zip(books, values), key=lambda tv: -abs(tv[1][1]))[:TOP_INFLUENTIAL]}
        without_top = _cluster_ci([v for t, v in zip(books, values) if t not in top], _mean, resamples)
        out["contrasts"][label] = {
            "method": method,
            "d": strip(d),
            "share_method_better": strip(share),
            "p_value": round(p, 6),
            "p_holm": round(holm[1][label], 6),
            "wording": _exploratory_wording(d["value"], holm[1][label], share["ci"]),
            "d_without_top": {"books_removed": TOP_INFLUENTIAL, **strip(without_top)},
            "monte_carlo": {
                "d_replicate_2": d2["value"],
                "abs_difference": round(abs(d["value"] - d2["value"]), 6),
                "wording_replicate_2": _exploratory_wording(d2["value"], holm[2][label], share2["ci"])},
            "median_d": strip(_cluster_ci(values, _median, resamples)),
            "d_interval_score_50": strip(_cluster_ci(paired(method, field=3), _mean, resamples)),
            "coverage_95_difference": strip(_cluster_ci(paired(method, field=4), _mean, resamples)),
        }
    for method, label in SENSITIVITIES.items():
        out["sensitivities"][method] = {
            "of": label,
            "d": strip(_cluster_ci(paired(method), _mean, resamples)),
            "share_method_better": strip(_cluster_ci(paired(method), _share_positive, resamples)),
            "coverage_95_difference": strip(_cluster_ci(paired(method, field=4), _mean, resamples)),
        }
    return out


def incurred_scoreboard(con) -> dict:
    """The reported-incurred scoreboard (never compared with the paid methods)."""
    counts = rows(con, """
        select
            (select count(*) from fct_reserve_backtest where is_scored)          as scored_paid_books,
            count(*)                                                             as with_incurred_estimate,
            count(*) filter (where is_scored_normal)                             as with_complete_outcome,
            count(*) filter (where is_scored)                                    as scored,
            count(*) filter (where is_scored_normal and not is_scored)           as nonpositive_reserve,
            count(*) filter (where is_scored and n_negative_known_bulk > 0)      as scored_with_negative_bulk,
            -- reported incurred fell after the valuation date: a lognormal cannot cover it
            count(*) filter (where is_scored and actual_reserve <= 0)            as scored_actual_nonpositive,
            median(mack_cv) filter (where is_scored)                             as median_mack_cv
        from fct_incurred_backtest""")[0]
    return {
        **counts,
        "intervals": rows(con, "select * from mart_incurred__scoreboard order by check_order"),
        "pit_deciles": rows(con, """
            select r.range as decile, count(b.pit) as triangles
            from range(0, 10) as r
            left join fct_incurred_backtest as b
                on b.is_scored and least(floor(b.pit * 10), 9)::int = r.range
            group by r.range order by decile"""),
    }


GLM_TOLERANCE = 1e-9  # relative; the SQL fit must equal statsmodels' to within this
LORENZ_PLANS = ("minimum_bias", "one_way:bonus_malus")


def _glm_check(con) -> float:
    """Refit chapter 6 with statsmodels on the warehouse's own rating cells and return
    the largest relative difference from the SQL relativities. (tests/test_pricing.py
    does the same from the raw file, with no SQL in the path.) Only a bound goes into
    results.json: the difference itself is rounding noise that varies run to run."""
    import numpy as np
    import pandas as pd
    import statsmodels.api as sm

    factors = ["area", "bonus_malus", "driver_age", "fuel", "vehicle_age", "vehicle_brand", "vehicle_power"]
    cells = con.sql(f"select {', '.join(factors)}, exposure, claim_count from int_pricing__rating_cells").df()
    sql = {(f, lvl): (rel, base) for f, lvl, rel, base in con.sql(
        "select factor, level, relativity, base_level from fct_pricing__relativities").fetchall()}
    base = {f: b for (f, _), (_, b) in sql.items()}
    dummies = [
        pd.get_dummies(pd.Categorical(cells[f], categories=[base[f]] + sorted(set(cells[f]) - {base[f]})),
                       prefix=f, prefix_sep="=", drop_first=True, dtype=float)
        for f in factors
    ]
    fit = sm.GLM(cells["claim_count"], sm.add_constant(pd.concat(dummies, axis=1)),
                 family=sm.families.Poisson(), offset=np.log(cells["exposure"])).fit(tol=1e-12, maxiter=100)
    return max(
        abs(rel / (1.0 if lvl == base[f] else float(np.exp(fit.params[f"{f}={lvl}"]))) - 1)
        for (f, lvl), (rel, _) in sql.items()
    )


MATCHED_AMOUNTS = """
    with matched as (
        select c.claim_amount from stg_fremtpl__claim_amounts as c
        semi join int_pricing__policies as p using (policy_id)
    )"""


def pricing(con) -> dict:
    """M4, the French motor pricing case (chapters 3-6). Separate data, separate case."""
    glm_difference = _glm_check(con)
    if glm_difference >= GLM_TOLERANCE:
        raise SystemExit(f"minimum-bias relativities differ from statsmodels by {glm_difference:.2e}")
    credibility = rows(con, """
        select region, policies, exposure, claims, own_frequency, credibility, credibility_frequency
        from mart_pricing__region_credibility order by exposure""")
    parameters = rows(con, """
        select any_value(s2) as s2, any_value(tau2) as tau2, any_value(k) as k,
               any_value(collective_frequency) as collective_frequency, count(*) as regions
        from mart_pricing__region_credibility""")[0]
    lorenz = {
        plan: [[round(x, 4), round(y, 4)] for x, y in con.sql(
            f"select x, y from mart_pricing__lorenz where plan = '{plan}' order by x, y").fetchall()]
        for plan in LORENZ_PLANS
    }
    return {
        "ingest": rows(con, "select * from mart_pricing__ingest_checks")[0],
        # severity uses only the amounts that match a policy, as the models do
        "claim_amounts": rows(con, MATCHED_AMOUNTS + """
            select count(*) as amounts,
                   avg(claim_amount::decimal(18, 2)) as mean,
                   median(claim_amount) as median,
                   count(*) filter (where claim_amount >= 100000) as large_claims,
                   (sum(claim_amount::decimal(18, 2)) filter (where claim_amount >= 100000)
                       / sum(claim_amount::decimal(18, 2)))::double as large_claim_share,
                   count(*) filter (where claim_amount in (select claim_amount from (
                       select claim_amount, count(*) as n from matched
                       group by claim_amount order by n desc, claim_amount limit 3)))
                       as top_three_amount_claims
            from matched""")[0],
        "top_claim_amounts": rows(con, MATCHED_AMOUNTS + """
            select claim_amount, count(*) as claims from matched
            group by claim_amount order by claims desc, claim_amount limit 3"""),
        "one_way": rows(con, """
            select factor, level, level_order, policies, exposure, exposure_share, claims,
                   frequency, frequency_index, claim_amounts, mean_severity, median_severity,
                   large_claim_share
            from mart_pricing__one_way order by factor, level_order"""),
        "relativities": rows(con, """
            select factor, level, level_order, is_base, exposure, claims, frequency,
                   one_way_relativity, relativity
            from fct_pricing__relativities order by factor, level_order"""),
        # why young drivers' one-way relativity shrinks once bonus-malus is in the model
        "high_bonus_malus_share": rows(con, """
            select avg((bonus_malus in ('81–100', '101+'))::int) filter (where driver_age = '18–20')
                       as drivers_18_20,
                   avg((bonus_malus in ('81–100', '101+'))::int) as all_policies
            from int_pricing__policies""")[0],
        "base_frequency": rows(con, "select any_value(base_frequency) as f from fct_pricing__relativities")[0]["f"],
        "n_rating_cells": rows(con, "select count(*) as n from int_pricing__rating_cells")[0]["n"],
        "bailey_sweeps": rows(con, "select any_value(sweeps) as s from fct_pricing__relativities")[0]["s"],
        "glm_relative_difference_below": GLM_TOLERANCE,
        "gini": rows(con, """
            select plan, factor, policies, exposure, claims, predicted_claims, poisson_deviance,
                   gini, distinct_predictions
            from mart_pricing__gini order by gini desc, plan"""),
        "lorenz": lorenz,
        "credibility": {**parameters, "regions_by_exposure": credibility,
                        "holdout_check": rows(con, """
                            select predictor, regions, holdout_claims, predicted_claims, poisson_deviance
                            from mart_pricing__credibility_check order by poisson_deviance""")},
    }


LEDGER_PARAMETERS = ["ledger_seed", "ledger_first_start", "ledger_start_window_days", "ledger_adjusters",
                     "ledger_max_payments", "ledger_report_lag_days", "ledger_payment_gap_days",
                     "ledger_reopen_gap_days", "ledger_reopen_rate", "ledger_reassign_rate",
                     "ledger_first_valuation", "ledger_last_valuation", "ledger_recurring_amount_count"]


def ledger(con) -> dict:
    """M5, SQL patterns on a SYNTHETIC claims ledger (chapters 2, 10-12). The amounts are
    the real freMTPL2 claim amounts; dates, payments, reserves, adjusters and status
    changes are simulated, so every number here describes the generator."""
    # the settings the warehouse was built with, not dbt_project.yml's defaults
    built = rows(con, "select * from int_ledger__parameters")[0]
    # the example: the first-reported claim that was both reassigned and reopened, and
    # sat closed over a quarter end before it reopened, so its as-of answer changes
    example_id = rows(con, """
        select e.claim_id
        from mart_ledger__status_episodes as e
        join fct_ledger__claims as c using (claim_id)
        join int_ledger__valuation_dates as v
          on v.valuation_date >= e.started and v.valuation_date < e.ended
        where e.status = 'closed' and c.is_reassigned
        order by c.report_date, e.claim_id
        limit 1""")[0]["claim_id"]
    return {
        "parameters": {k: built[k] for k in LEDGER_PARAMETERS},
        "counts": rows(con, """
            select (select count(*) from int_ledger__policies) as policies,
                   count(*) as claims,
                   (select count(*) from stg_fremtpl__claim_amounts) - count(*) as amounts_without_policy,
                   (select count(*) from fct_ledger__transactions) as transactions,
                   (select count(*) from fct_ledger__transactions where transaction_type = 'payment') as payments,
                   (select count(*) from dim_ledger__claim_status_scd2) as status_versions,
                   sum(claim_amount)::double as total_amount,
                   count(*) filter (where is_reopened) as reopened,
                   count(*) filter (where is_reassigned) as reassigned,
                   avg(n_payments) as mean_payments,
                   min(accident_date) as first_accident,
                   max(accident_date) as last_accident,
                   max(closed_date) as last_close
            from fct_ledger__claims""")[0],
        "exposure_by_year": rows(con, """
            select calendar_year, policies_in_force, policies_wholly_in_year,
                   earned_exposure::double as earned_exposure
            from mart_ledger__exposure_by_year order by calendar_year"""),
        "total_exposure": rows(con, "select sum(exposure)::double as e from int_ledger__policies")[0]["e"],
        "as_of": rows(con, """
            select valuation_date, claims_reported, claims_open, paid_to_date::double as paid_to_date,
                   case_reserve::double as case_reserve, incurred::double as incurred
            from mart_ledger__as_of_snapshot order by valuation_date"""),
        "example": {
            "claim": rows(con, f"""
                select claim_id, claim_amount::double as claim_amount, accident_date, report_date,
                       closed_date, n_payments, first_adjuster_id, last_adjuster_id
                from fct_ledger__claims where claim_id = {example_id}""")[0],
            "versions": rows(con, f"""
                select version, status, adjuster_id, change_reason, valid_from, valid_to
                from dim_ledger__claim_status_scd2 where claim_id = {example_id} order by version"""),
            "transactions": rows(con, f"""
                select transaction_date, transaction_type, amount::double as amount, adjuster_id
                from fct_ledger__transactions where claim_id = {example_id}
                order by transaction_date, sequence_no"""),
            "as_of": rows(con, f"""
                select valuation_date, status, adjuster_id, version, paid_to_date::double as paid_to_date,
                       case_reserve::double as case_reserve, incurred::double as incurred
                from mart_ledger__claim_status_as_of where claim_id = {example_id}
                  and valuation_date <= (select closed_date from fct_ledger__claims
                                         where claim_id = {example_id}) + 92
                order by valuation_date"""),
        },
        "reopen_summary": rows(con, """
            select episode_kind, episodes, median_days, p90_days, claims, claims_reopened
            from mart_ledger__reopen_summary
            order by case episode_kind when 'first open' then 1 when 'closed before reopening' then 2 else 3 end"""),
        "benford": {
            sample: {
                **rows(con, f"""
                    select any_value(n) as n, any_value(chi2)::double as chi2,
                           any_value(log10_p_value) as log10_p_value
                    from mart_ledger__benford where sample = '{sample}'""")[0],
                "digits": rows(con, f"""
                    select digit, observed, observed_share, benford_share, expected
                    from mart_ledger__benford where sample = '{sample}' order by digit"""),
            }
            for sample in ("all amounts", "without recurring amounts")
        },
        "recurring_amounts": rows(con, f"""
            select claim_amount::double as claim_amount, count(*) as claims from fct_ledger__claims
            group by claim_amount having count(*) >= {built["ledger_recurring_amount_count"]}
            order by claims desc, claim_amount"""),
        "adjuster_screen": rows(con, """
            select adjuster_id, adjuster_name, payments, median_payment, robust_z,
                   any_value(median_of_medians) over () as median_of_medians, any_value(mad) over () as mad
            from mart_ledger__adjuster_screen order by adjuster_id"""),
    }


def dbt_test_counts() -> dict:
    """Count the tests defined in the dbt project, from the manifest of the last build."""
    manifest = json.loads((dbt_target_dir() / "manifest.json").read_text())
    data = sum(1 for n in manifest["nodes"].values() if n["resource_type"] == "test")
    return {"data_tests": data, "unit_tests": len(manifest.get("unit_tests", {}))}


def pinned_data() -> dict:
    """The manifest's SHA-256 for each raw file, after checking that the files dbt read
    (in raw_dir(), which $LOSS_LEDGER_RAW_DIR can move) still have those hashes, so the
    published hashes describe the bytes behind the results."""
    with (ROOT / "data" / "manifest.csv").open(newline="") as f:
        manifest = list(csv.DictReader(f))
    for r in manifest:
        path = raw_dir() / pathlib.PurePosixPath(r["path"]).name
        digest = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
        if digest.hexdigest() != r["sha256"]:
            raise SystemExit(f"{path} does not match its SHA-256 in data/manifest.csv: "
                             "results would be published under a hash that did not produce them")
    return {r["name"]: r["sha256"] for r in manifest}


def build_results(con) -> dict:
    data = pinned_data()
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
        "exploratory_contrasts": exploratory_contrasts(con),
        "apriori": rows(con, """
            select lob, count(distinct triangle_id) as books, any_value(apriori_sigma) as sigma,
                   any_value(sigma_is_pooled) as sigma_is_pooled,
                   median(apriori_loss_ratio) as median_apriori_loss_ratio
            from fct_reserve_apriori group by lob order by lob"""),
        "point_estimates": rows(con, """
            select method, lob, triangles, median_error_pct_of_estimate, nonpositive_estimates,
                   share_over, median_error_pct_of_premium
            from mart_benchmark__point_estimates order by method, is_total, lob"""),
        "incurred_scoreboard": incurred_scoreboard(con),
        "pricing": pricing(con),
        "ledger": ledger(con),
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


def write_methods_csv(con, path: pathlib.Path) -> None:
    """Every paid method's intervals per scored book (replicate 1), rounded in SQL."""
    con.sql(f"""
        copy (
            select triangle_id, method, round(lower_95, 2) as lower_95, round(upper_95, 2) as upper_95,
                   round(lower_50, 2) as lower_50, round(upper_50, 2) as upper_50, actual_reserve,
                   covered_95, covered_50, round(interval_score_95, 2) as interval_score_95,
                   round(pit, 6) as pit
            from fct_method_backtest where replicate = 1 order by triangle_id, method
        ) to '{str(path).replace("'", "''")}' (header)
    """)


def main() -> None:
    con = duckdb.connect(str(warehouse_path()), read_only=True)
    OUT.mkdir(exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(build_results(con), indent=2) + "\n")
    write_backtest_csv(con, OUT / "backtest_by_triangle.csv")
    write_methods_csv(con, OUT / "methods_by_triangle.csv")
    print(f"wrote {OUT / 'results.json'}, {OUT / 'backtest_by_triangle.csv'} and {OUT / 'methods_by_triangle.csv'}")


if __name__ == "__main__":
    main()
