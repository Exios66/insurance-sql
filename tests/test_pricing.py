"""M4's pricing models against independent references, with no SQL in the path.

The raw freMTPL2 files are read again with pandas, capped, banded (with the bands of
the seed pricing_factor_levels: the bands are data, shared on purpose) and split by
the same hash, and then:

- chapter 6: statsmodels fits the Poisson GLM; the SQL minimum-bias relativities must
  match it within 0.5% (the M4 milestone), and in fact match it to rounding error;
- chapter 5: the Gini of the GLM's hold-out predictions, computed in numpy;
- chapter 4: Buhlmann-Straub credibility, computed in pandas;
- the ingest counts.

The hand-computed Gini on a ten-row fixture is a dbt unit test
(dbt/models/marts/pricing/_pricing.yml). The last test checks that pricing stays a
separate case: no pricing model reads the CAS data, and no reserving model reads
pricing.
"""
import csv
import decimal
import hashlib
import json
import pathlib
import sys

import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from paths import dbt_target_dir  # noqa: E402

RAW_DIR = ROOT / "data" / "raw"
SEED = ROOT / "dbt" / "seeds" / "pricing_factor_levels.csv"
FREQ_COLUMNS = ["IDpol", "ClaimNb", "Exposure", "Area", "VehPower", "VehAge", "DrivAge",
                "BonusMalus", "VehBrand", "VehGas", "Density", "Region"]
NUMERIC = {"vehicle_power": "VehPower", "vehicle_age": "VehAge",
           "driver_age": "DrivAge", "bonus_malus": "BonusMalus"}
CATEGORICAL = {"area": "Area", "vehicle_brand": "VehBrand", "fuel": "VehGas"}
FACTORS = sorted([*NUMERIC, *CATEGORICAL])
MAX_CLAIM_COUNT = 4
HOLDOUT_MODULUS = 5


def _is_holdout(policy_id: int) -> bool:
    """DuckDB's md5_number: the MD5 digest read as a little-endian 128-bit integer."""
    digest = hashlib.md5(f"fremtpl-holdout|{policy_id}".encode()).digest()
    return int.from_bytes(digest, "little") % HOLDOUT_MODULUS == 0


@pytest.fixture(scope="module")
def policies():
    df = pd.read_csv(RAW_DIR / "freMTPL2freq.arff", comment="@", header=None,
                     names=FREQ_COLUMNS, quotechar="'", skipinitialspace=True)
    assert len(df) == 678_013
    df["policy_id"] = df["IDpol"].astype("int64")
    df["exposure"] = df["Exposure"].clip(upper=1.0)
    df["claims"] = df["ClaimNb"].clip(upper=MAX_CLAIM_COUNT)
    with SEED.open(newline="", encoding="utf-8") as f:
        bands = list(csv.DictReader(f))
    for factor, column in NUMERIC.items():
        rows = [b for b in bands if b["factor"] == factor]
        edges = [int(b["lower_bound"]) for b in rows]
        index = np.searchsorted(edges, df[column].to_numpy(), side="right") - 1
        assert (index >= 0).all() and (df[column].to_numpy() <= int(rows[-1]["upper_bound"])).all()
        df[factor] = np.array([b["level"] for b in rows])[index]
    for factor, column in CATEGORICAL.items():
        df[factor] = df[column].str.strip()
        assert set(df[factor]) <= {b["level"] for b in bands if b["factor"] == factor}
    df["region"] = df["Region"].str.strip()
    df["holdout"] = [_is_holdout(i) for i in df["policy_id"]]
    return df


@pytest.fixture(scope="module")
def glm(policies):
    """statsmodels' Poisson GLM on the training sample, each factor's base level the
    one with the most training exposure (ties broken by name, as in the SQL)."""
    train = policies[~policies["holdout"]]
    cells = train.groupby(FACTORS, as_index=False)[["exposure", "claims"]].sum()
    base = {}
    for f in FACTORS:
        by_level = cells.groupby(f)["exposure"].sum()
        base[f] = sorted(by_level.index, key=lambda lvl: (-by_level[lvl], lvl))[0]
    dummies = [
        pd.get_dummies(pd.Categorical(cells[f], categories=[base[f]] + sorted(set(cells[f]) - {base[f]})),
                       prefix=f, prefix_sep="=", drop_first=True, dtype=float)
        for f in FACTORS
    ]
    X = sm.add_constant(pd.concat(dummies, axis=1))
    fit = sm.GLM(cells["claims"], X, family=sm.families.Poisson(),
                 offset=np.log(cells["exposure"])).fit(tol=1e-12, maxiter=100)
    relativities = {(f, lvl): 1.0 if lvl == base[f] else float(np.exp(fit.params[f"{f}={lvl}"]))
                    for f in FACTORS for lvl in set(cells[f])}
    return {"base": base, "relativities": relativities, "base_frequency": float(np.exp(fit.params["const"]))}


@pytest.fixture(scope="module")
def sql_relativities(warehouse):
    rows = warehouse.sql("""
        select factor, level, base_level, relativity, base_frequency
        from fct_pricing__relativities""").fetchall()
    return rows


def test_split_matches_the_warehouse(policies, warehouse):
    holdout = set(policies.loc[policies["holdout"], "policy_id"])
    sql = {r[0] for r in warehouse.sql(
        "select policy_id from int_pricing__policies where sample = 'holdout'").fetchall()}
    assert holdout == sql
    assert 0.19 < len(holdout) / len(policies) < 0.21


def test_ingest_counts(policies, warehouse):
    sev = pd.read_csv(RAW_DIR / "freMTPL2sev.arff", comment="@", header=None,
                      names=["IDpol", "ClaimAmount"])
    row = warehouse.sql("""
        select policies, claim_amounts, policies_exposure_capped, policies_claim_count_capped,
               claim_amounts_without_policy, policies_with_claims_without_amounts, claims
        from mart_pricing__ingest_checks""").fetchall()[0]
    with_amounts = set(sev["IDpol"].astype("int64"))
    expected = (
        len(policies),
        len(sev),
        int((policies["Exposure"] > 1).sum()),
        int((policies["ClaimNb"] > MAX_CLAIM_COUNT).sum()),
        int((~sev["IDpol"].astype("int64").isin(policies["policy_id"])).sum()),
        int(((policies["ClaimNb"] > 0) & ~policies["policy_id"].isin(with_amounts)).sum()),
        int(policies["claims"].sum()),
    )
    assert row == expected
    assert expected[:2] == (678_013, 26_639)  # the dataset documentation's counts


def test_claim_amount_total_is_exact(warehouse):
    """The amounts are whole cents, so their total is exact, whatever order the threads
    add them in. A plain sum of doubles moved the sixth decimal between builds."""
    sev = pd.read_csv(RAW_DIR / "freMTPL2sev.arff", comment="@", header=None,
                      names=["IDpol", "ClaimAmount"], dtype={"ClaimAmount": str})
    cents = [decimal.Decimal(a.strip()) * 100 for a in sev["ClaimAmount"]]
    assert all(c == c.to_integral_value() for c in cents)
    total = sum(cents) / 100
    sql = warehouse.sql("select claim_amount_total from mart_pricing__ingest_checks").fetchall()[0][0]
    assert sql == float(total)


def test_relativities_match_statsmodels_within_half_a_percent(glm, sql_relativities):
    """M4's done-when: every relativity within 0.5% of statsmodels."""
    assert len(sql_relativities) == len(glm["relativities"])
    for factor, level, base_level, relativity, _ in sql_relativities:
        assert base_level == glm["base"][factor]
        assert relativity == pytest.approx(glm["relativities"][(factor, level)], rel=0.005), (factor, level)


def test_minimum_bias_is_the_glm_maximum_likelihood_fit(glm, sql_relativities):
    """Bailey's balance equations are the Poisson score equations, so the iteration
    converges to the GLM fit itself, not merely near it."""
    worst = max(abs(rel / glm["relativities"][(f, lvl)] - 1) for f, lvl, _, rel, _ in sql_relativities)
    assert worst < 1e-8
    assert sql_relativities[0][4] == pytest.approx(glm["base_frequency"], rel=1e-8)


def _gini(predicted: np.ndarray, exposure: np.ndarray, claims: np.ndarray) -> float:
    """Ordered Lorenz curve on distinct predictions (ties enter as one step), area by
    trapezoids, Gini = 1 - 2 * area."""
    frame = pd.DataFrame({"p": predicted, "e": exposure, "n": claims}).groupby("p").sum().sort_index()
    x = np.concatenate([[0.0], frame["e"].cumsum().to_numpy() / frame["e"].sum()])
    y = np.concatenate([[0.0], frame["n"].cumsum().to_numpy() / frame["n"].sum()])
    return float(1 - 2 * np.sum(np.diff(x) * (y[1:] + y[:-1]) / 2))


def test_gini_of_the_glm_on_the_holdout(policies, glm, warehouse):
    hold = policies[policies["holdout"]]
    log_rate = np.log(glm["base_frequency"]) + sum(
        np.log(hold[f].map(lambda lvl, f=f: glm["relativities"][(f, lvl)]).to_numpy(dtype=float))
        for f in FACTORS)
    predicted = np.round(np.exp(log_rate), 12)
    expected = _gini(predicted, hold["exposure"].to_numpy(), hold["claims"].to_numpy())
    sql = warehouse.sql("select gini from mart_pricing__gini where plan = 'minimum_bias'").fetchall()[0][0]
    assert sql == pytest.approx(expected, abs=1e-6)
    flat = warehouse.sql("select gini from mart_pricing__gini where plan = 'flat'").fetchall()[0][0]
    assert flat == 0


def test_policies_in_one_rating_cell_tie_exactly(policies, warehouse):
    """The Lorenz curve groups tied predictions into one step, so every rating cell must
    give one prediction, on every build: as many distinct predictions as distinct cells."""
    cells = len(policies[policies["holdout"]].drop_duplicates(FACTORS))
    sql = warehouse.sql("""
        select distinct_predictions,
               (select count(distinct predicted_frequency) from fct_pricing__holdout_scores
                where plan = 'minimum_bias')
        from mart_pricing__gini where plan = 'minimum_bias'""").fetchall()[0]
    assert sql == (cells, cells)


def test_buhlmann_straub_credibility(policies, warehouse):
    train = policies[~policies["holdout"]].assign(x=lambda d: d["claims"] / d["exposure"])
    g = train.groupby("region")
    w_i = g["exposure"].sum()
    xbar_i = g.apply(lambda d: np.average(d["x"], weights=d["exposure"]), include_groups=False)
    n_i = g.size()
    s2 = sum(
        float(np.sum(d["exposure"] * (d["x"] - xbar_i[r]) ** 2)) for r, d in g
    ) / float((n_i - 1).sum())
    w = w_i.sum()
    xbar = float((w_i * xbar_i).sum() / w)
    tau2 = (float((w_i * (xbar_i - xbar) ** 2).sum()) - (len(w_i) - 1) * s2) / (w - float((w_i**2).sum()) / w)
    assert tau2 > 0
    z = w_i / (w_i + s2 / tau2)
    xz = float((z * xbar_i).sum() / z.sum())
    estimate = z * xbar_i + (1 - z) * xz
    rows = warehouse.sql("""
        select region, credibility, credibility_frequency, s2, tau2
        from mart_pricing__region_credibility""").fetchall()
    assert len(rows) == len(w_i)
    for region, cred, freq, sql_s2, sql_tau2 in rows:
        assert sql_s2 == pytest.approx(s2, rel=1e-9)
        assert sql_tau2 == pytest.approx(tau2, rel=1e-9)
        assert cred == pytest.approx(z[region], rel=1e-9)
        assert freq == pytest.approx(estimate[region], rel=1e-9)


def test_pricing_is_a_separate_case():
    """No pricing model reads the CAS reserving data, and no reserving model reads
    pricing: the two cases share a warehouse, not data. The synthetic ledger (tag
    `ledger`, M5) reads the French motor claim amounts on purpose; its own lineage is
    checked in tests/test_ledger.py."""
    manifest = json.loads((dbt_target_dir() / "manifest.json").read_text())
    nodes = {**manifest["nodes"], **manifest["sources"]}

    def is_pricing(uid: str) -> bool:
        node = nodes[uid]
        return "pricing" in node.get("tags", []) or node.get("source_name") == "fremtpl"

    def upstream(uid: str, seen: set) -> set:
        for parent in nodes[uid].get("depends_on", {}).get("nodes", []):
            if parent not in seen:
                seen.add(parent)
                upstream(parent, seen)
        return seen

    models = [uid for uid, n in manifest["nodes"].items()
              if n["resource_type"] == "model" and n["package_name"] == "loss_ledger"]
    pricing = [uid for uid in models if is_pricing(uid)]
    assert len(pricing) >= 10
    for uid in models:
        if "ledger" in nodes[uid]["tags"]:
            continue
        parents = upstream(uid, set())
        if is_pricing(uid):
            assert all(is_pricing(p) for p in parents), uid
        else:
            assert not any(is_pricing(p) for p in parents), uid
