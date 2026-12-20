"""M5's synthetic claims ledger against independent recomputations, with no SQL in the
path but the reads.

The ledger is SYNTHETIC: the claim amounts are the real freMTPL2 ones, everything else
is drawn from hash-based uniforms. These tests check that

- the ledger reads only the French motor files, and nothing else reads the ledger;
- its amounts are the raw file's, to the cent, and its payments add back to them;
- its draws are the ones a Python mirror of the hash makes (tests/odp_reference.py);
- each pattern's mart matches the same question answered in pandas, numpy or scipy:
  exposure by calendar year (chapter 2), the as-of join (10), gaps and islands (11),
  Benford's chi-square and the adjusters' robust z-scores (12).

Each pattern also has a dbt unit test on a hand-made fixture
(dbt/models/marts/ledger/_ledger.yml).
"""
import datetime as dt
import itertools
import json
import math
import pathlib
import sys

import numpy as np
import pandas as pd
import pytest
import yaml
from scipy import integrate, stats

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
from odp_reference import uniforms  # noqa: E402
from paths import dbt_target_dir  # noqa: E402

RAW_DIR = ROOT / "data" / "raw"
VARS = yaml.safe_load((ROOT / "dbt" / "dbt_project.yml").read_text())["vars"]
FIRST_START = dt.date.fromisoformat(VARS["ledger_first_start"])
SAMPLE = 500


def _df(warehouse, sql: str) -> pd.DataFrame:
    return warehouse.sql(sql).df()


def _uniform(stream: str, *keys, k: int = 0) -> float:
    return uniforms(VARS["ledger_seed"], stream, *keys)[k]


def test_ledger_reads_only_the_french_motor_files():
    """The ledger's inputs are the freMTPL2 policies and claim amounts, never the CAS
    reserving data; and no other model reads the ledger."""
    manifest = json.loads((dbt_target_dir() / "manifest.json").read_text())
    nodes = {**manifest["nodes"], **manifest["sources"]}

    def upstream(uid: str, seen: set) -> set:
        for parent in nodes[uid].get("depends_on", {}).get("nodes", []):
            if parent not in seen:
                seen.add(parent)
                upstream(parent, seen)
        return seen

    models = {uid: n for uid, n in manifest["nodes"].items()
              if n["resource_type"] == "model" and n["package_name"] == "loss_ledger"}
    ledger = {uid for uid, n in models.items() if "ledger" in n["tags"]}
    assert len(ledger) == 17
    allowed = {"model.loss_ledger.stg_fremtpl__policies", "model.loss_ledger.stg_fremtpl__claim_amounts",
               "source.loss_ledger.fremtpl.freMTPL2freq", "source.loss_ledger.fremtpl.freMTPL2sev"}
    outside = set().union(*(upstream(uid, set()) for uid in ledger)) - ledger
    assert outside <= allowed, outside
    for uid in set(models) - ledger:
        assert not upstream(uid, set()) & ledger, uid


@pytest.fixture(scope="module")
def raw_amounts():
    df = pd.read_csv(RAW_DIR / "freMTPL2sev.arff", comment="@", header=None,
                     names=["IDpol", "ClaimAmount"], skipinitialspace=True)
    df["policy_id"] = df["IDpol"].astype("int64")
    df["amount_cents"] = (df["ClaimAmount"] * 100).round().astype("int64")
    return df


@pytest.fixture(scope="module")
def claims(warehouse):
    return _df(warehouse, """
        select c.claim_id, c.policy_id, c.claim_seq, c.amount_cents, c.accident_date,
               c.report_date, c.n_payments, c.is_reopened, c.close_after, c.reopen_gap_days,
               c.first_adjuster_id, c.is_reassigned, c.second_adjuster_id, c.first_reserve_cents,
               p.start_date, p.end_date, p.term_days
        from int_ledger__claims as c join int_ledger__policies as p using (policy_id)""")


@pytest.fixture(scope="module")
def transactions(warehouse):
    return _df(warehouse, """
        select claim_id, transaction_id, transaction_date, sequence_no, transaction_type,
               amount::double as amount, round(amount * 100)::bigint as cents, adjuster_id
        from fct_ledger__transactions""")


@pytest.fixture(scope="module")
def versions(warehouse):
    return _df(warehouse, "select * from dim_ledger__claim_status_scd2 order by claim_id, version")


def test_amounts_are_the_real_claim_amounts(raw_amounts, claims, warehouse):
    """Every raw amount on a policy in the frequency file is a claim, to the cent."""
    policies = set(_df(warehouse, "select policy_id from stg_fremtpl__policies")["policy_id"])
    on_policy = raw_amounts[raw_amounts["policy_id"].isin(policies)]
    assert len(raw_amounts) - len(on_policy) == 195
    raw = on_policy.groupby("policy_id")["amount_cents"].apply(sorted)
    ledger = claims.groupby("policy_id")["amount_cents"].apply(sorted)
    assert len(ledger) == len(raw)
    assert (ledger.sort_index() == raw.sort_index()).all()


def test_payments_add_back_and_reserves_end_at_zero(claims, transactions):
    pay = transactions[transactions["transaction_type"] == "payment"]
    paid = pay.groupby("claim_id")["cents"].sum()
    count = pay.groupby("claim_id").size()
    reserve = transactions[transactions["transaction_type"] == "reserve"].groupby("claim_id")["cents"].sum()
    c = claims.set_index("claim_id")
    assert (paid.reindex(c.index) == c["amount_cents"]).all()
    assert (count.reindex(c.index) == c["n_payments"]).all()
    # the reserve movements net to the payments: every claim ends with nothing held
    assert (reserve.reindex(c.index) == 0).all()
    assert (pay["cents"] > 0).all()


def test_draws_match_a_python_mirror_of_the_hash(claims):
    """A sample of claims, every draw recomputed from MD5 in Python."""
    sample = claims.sample(SAMPLE, random_state=0)
    for r in sample.itertuples():
        key = (r.policy_id, r.claim_seq)
        start = FIRST_START + dt.timedelta(
            days=math.floor(_uniform("policy_start", r.policy_id) * VARS["ledger_start_window_days"]))
        assert r.start_date.date() == start
        accident = start + dt.timedelta(days=math.floor(_uniform("accident", *key, k=0) * r.term_days))
        assert r.accident_date.date() == accident
        lag = math.floor(-math.log(_uniform("accident", *key, k=1)) * VARS["ledger_report_lag_days"])
        assert r.report_date.date() == accident + dt.timedelta(days=lag)
        n = min(1 + math.floor(_uniform("accident", *key, k=2) * VARS["ledger_max_payments"]), r.amount_cents)
        assert r.n_payments == n
        reopened = n >= 2 and _uniform("reopen", *key, k=0) < VARS["ledger_reopen_rate"]
        assert bool(r.is_reopened) == reopened
        if reopened:
            assert r.close_after == 1 + math.floor(_uniform("reopen", *key, k=1) * (n - 1))
        gap = 30 + math.floor(-math.log(_uniform("reopen", *key, k=2)) * VARS["ledger_reopen_gap_days"])
        assert r.reopen_gap_days == gap
        first = 1 + math.floor(_uniform("adjuster", *key, k=0) * VARS["ledger_adjusters"])
        assert r.first_adjuster_id == first
        assert bool(r.is_reassigned) == (_uniform("adjuster", *key, k=1) < VARS["ledger_reassign_rate"])
        if r.is_reassigned:
            step = 1 + math.floor(_uniform("adjuster", *key, k=2) * (VARS["ledger_adjusters"] - 1))
            assert r.second_adjuster_id == 1 + (first - 1 + step) % VARS["ledger_adjusters"]
            assert r.second_adjuster_id != first
        reserve = math.floor(r.amount_cents * (0.5 + _uniform("reserve", *key)) + 0.5)
        assert r.first_reserve_cents == reserve


def test_accidents_fall_in_the_policy_term(claims):
    assert (claims["accident_date"] >= claims["start_date"]).all()
    assert (claims["accident_date"] < claims["end_date"]).all()
    assert (claims["report_date"] >= claims["accident_date"]).all()


def test_exposure_by_year_in_numpy(warehouse):
    """Chapter 2: each policy's exposure earned pro rata to its days in each year."""
    p = _df(warehouse, "select exposure, term_days, start_date, end_date from int_ledger__policies")
    start, end = p["start_date"].to_numpy("datetime64[D]"), p["end_date"].to_numpy("datetime64[D]")
    years = range(start.min().astype(object).year, (end.max() - 1).astype(object).year + 1)
    expected = {}
    for y in years:
        lo, hi = np.datetime64(f"{y}-01-01"), np.datetime64(f"{y + 1}-01-01")
        days = (np.minimum(end, hi) - np.maximum(start, lo)).astype(int)
        inside = days > 0
        expected[y] = (int(inside.sum()), int((days == p["term_days"].to_numpy()).sum()),
                       float((p["exposure"] * np.where(inside, days, 0) / p["term_days"]).sum()))
    sql = {r[0]: r[1:] for r in warehouse.sql(
        "select calendar_year, policies_in_force, policies_wholly_in_year, earned_exposure::double "
        "from mart_ledger__exposure_by_year").fetchall()}
    assert set(sql) == {y for y, e in expected.items() if e[0]}
    for y, (count, whole, earned) in sql.items():
        assert (count, whole) == expected[y][:2]
        assert earned == pytest.approx(expected[y][2], rel=1e-9)
    assert sum(e[2] for e in sql.values()) == pytest.approx(p["exposure"].sum(), rel=1e-12)


def test_as_of_matches_pandas_merge_asof(claims, transactions, versions, warehouse):
    """Chapter 10: status from the latest version, balances from the running sums of
    the transactions, both on or before each quarter end."""
    dates = pd.date_range(VARS["ledger_first_valuation"], VARS["ledger_last_valuation"], freq="QE")
    left = (claims[["claim_id", "report_date"]].merge(pd.DataFrame({"valuation_date": dates}), how="cross")
            .query("report_date <= valuation_date").sort_values("valuation_date"))
    t = transactions.sort_values(["claim_id", "transaction_date", "sequence_no"]).copy()
    t["paid"] = t["amount"].where(t["transaction_type"] == "payment", 0).groupby(t["claim_id"]).cumsum()
    t["reserve"] = t["amount"].where(t["transaction_type"] == "reserve", 0).groupby(t["claim_id"]).cumsum()
    balances = t.groupby(["claim_id", "transaction_date"], as_index=False).last().sort_values("transaction_date")
    v = versions.sort_values("valid_from")
    out = pd.merge_asof(left, v[["claim_id", "valid_from", "status", "adjuster_id", "version"]],
                        left_on="valuation_date", right_on="valid_from", by="claim_id")
    out = pd.merge_asof(out.sort_values("valuation_date"), balances[["claim_id", "transaction_date", "paid", "reserve"]],
                        left_on="valuation_date", right_on="transaction_date", by="claim_id")
    out[["paid", "reserve"]] = out[["paid", "reserve"]].fillna(0)
    sql = _df(warehouse, """
        select valuation_date, claim_id, status, adjuster_id, version,
               paid_to_date::double as paid_to_date, case_reserve::double as case_reserve
        from mart_ledger__claim_status_as_of""")
    m = out.merge(sql, on=["valuation_date", "claim_id"], how="outer", indicator=True)
    assert (m["_merge"] == "both").all()
    assert len(m) == len(sql) and len(m) > 300_000
    assert (m["status_x"] == m["status_y"]).all()
    assert (m["adjuster_id_x"] == m["adjuster_id_y"]).all()
    assert (m["version_x"] == m["version_y"]).all()
    assert np.allclose(m["paid"], m["paid_to_date"], atol=1e-6)
    assert np.allclose(m["reserve"], m["case_reserve"], atol=1e-6)
    # what the as-of join must mean: a closed claim holds no reserve, an open one does
    assert (m.loc[m["status_x"] == "closed", "reserve"].abs() < 1e-9).all()
    assert (m.loc[m["status_x"] == "open", "reserve"] > 0).all()


def test_episodes_by_walking_each_claims_history(versions, warehouse):
    """Chapter 11: consecutive versions with one status merged in a plain loop."""
    expected = []
    for claim_id, rows in itertools.groupby(versions.itertuples(), key=lambda r: r.claim_id):
        for n, (status, run) in enumerate(itertools.groupby(rows, key=lambda r: r.status), start=1):
            run = list(run)
            ended = run[-1].valid_to
            ended = None if pd.isna(ended) else ended.date()
            expected.append((claim_id, n, status, run[0].valid_from.date(), ended, len(run)))
    sql = [(r[0], r[1], r[2], r[3], r[4], r[5]) for r in warehouse.sql(
        "select claim_id, episode_no, status, started, ended, versions "
        "from mart_ledger__status_episodes order by claim_id, episode_no").fetchall()]
    assert sql == expected

    episodes = pd.DataFrame(expected, columns=["claim_id", "n", "status", "started", "ended", "versions"])
    episodes["days"] = [(e - s).days if e else None for s, e in zip(episodes["started"], episodes["ended"])]
    kinds = {
        "first open": episodes.query("status == 'open' and n == 1")["days"],
        "reopened": episodes.query("status == 'open' and n > 1")["days"],
        "closed before reopening": episodes[(episodes["status"] == "closed") & episodes["ended"].notna()]["days"],
    }
    summary = {r[0]: r[1:] for r in warehouse.sql(
        "select episode_kind, episodes, median_days, p90_days from mart_ledger__reopen_summary").fetchall()}
    for kind, days in kinds.items():
        days = days.astype(float)
        assert summary[kind] == (len(days), pytest.approx(days.quantile(0.5)), pytest.approx(days.quantile(0.9)))


def _log10_tail_chi2_8(x: float) -> float:
    """log10 P(chi2_8 > x) by numerical integration of the density t^3 e^(-t/2) / 96
    with e^(-x/2) taken outside, so it stays finite where scipy's logsf gives -inf."""
    rest, _ = integrate.quad(lambda s: (x + s) ** 3 * math.exp(-s / 2) / 96, 0, math.inf)
    return (-x / 2 + math.log(rest)) / math.log(10)


def test_benford_chi_square_with_scipy(raw_amounts, claims, warehouse):
    """Chapter 12: first digits of the ledger's amounts, chi-square and p from scipy."""
    amounts = claims["amount_cents"] / 100
    counts = amounts.value_counts()
    recurring = counts[counts >= VARS["ledger_recurring_amount_count"]].index
    shares = np.log10(1 + 1 / np.arange(1, 10))
    for sample, values in [("all amounts", amounts), ("without recurring amounts", amounts[~amounts.isin(recurring)])]:
        digits = values.map(lambda a: int(str(int(math.floor(a)))[0]))
        observed = np.bincount(digits, minlength=10)[1:]
        chi2, p = stats.chisquare(observed, shares * len(values))
        rows = warehouse.sql(f"""
            select digit, observed, n, chi2, p_value, log10_p_value from mart_ledger__benford
            where sample = '{sample}' order by digit""").fetchall()
        assert [r[1] for r in rows] == observed.tolist()
        assert rows[0][2] == len(values)
        assert float(rows[0][3]) == pytest.approx(chi2, abs=1e-8)
        assert rows[0][4] == pytest.approx(p, rel=1e-6, abs=1e-300)
        assert rows[0][4] == pytest.approx(stats.chi2.sf(chi2, 8), rel=1e-6, abs=1e-300)
        assert rows[0][5] == pytest.approx(_log10_tail_chi2_8(chi2), rel=1e-9)


def test_adjuster_robust_z_in_pandas(transactions, warehouse):
    """Chapter 12: median payment per adjuster against the median and MAD of all."""
    medians = transactions[transactions["transaction_type"] == "payment"].groupby("adjuster_id")["amount"].median()
    centre = medians.median()
    mad = (medians - centre).abs().median()
    z = 0.6745 * (medians - centre) / mad
    sql = {r[0]: r[1:] for r in warehouse.sql(
        "select adjuster_id, median_payment, robust_z from mart_ledger__adjuster_screen").fetchall()}
    assert set(sql) == set(range(1, VARS["ledger_adjusters"] + 1)) == set(medians.index)
    for adjuster, (median, robust_z) in sql.items():
        assert median == pytest.approx(medians[adjuster], rel=1e-12)
        assert robust_z == pytest.approx(z[adjuster], rel=1e-9, abs=1e-12)
