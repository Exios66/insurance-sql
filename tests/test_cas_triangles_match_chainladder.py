"""A sample of real CAS triangles: SQL estimates against chainladder, fed from the raw CSV.

The reference path never touches dbt: it reads data/raw/clrd2025.csv with pandas, cuts
it at the valuation year, and fits chainladder's Mack model. Agreement means the SQL's
partitioning by triangle, valuation cut and covariance terms are right on real data,
not only on the textbook example.
"""
import chainladder as cl
import pandas as pd
import pytest

from conftest import RAW

SAMPLE_SIZE = 40


@pytest.fixture(scope="module")
def sample(warehouse):
    # Deterministic, spread across lines: every k-th scored triangle in id order.
    ids = [r[0] for r in warehouse.sql(
        "select triangle_id from fct_reserve_backtest where is_scored order by triangle_id").fetchall()]
    step = max(1, len(ids) // SAMPLE_SIZE)
    return ids[::step][:SAMPLE_SIZE]


@pytest.fixture(scope="module")
def reference(sample):
    raw = pd.read_csv(RAW)
    raw["triangle_id"] = raw["LOB"].str.strip().str.lower() + ":" + raw["GRCODE"].astype(str)
    known = raw[raw["triangle_id"].isin(sample) & (raw["DevelopmentYear"] <= 2007)]
    tri = cl.Triangle(
        known, origin="AccidentYear", development="DevelopmentYear",
        columns=["CumPaidLoss"], index=["triangle_id"], cumulative=True,
    )
    dev = cl.Development(sigma_interpolation="mack").fit_transform(tri)
    model = cl.MackChainladder().fit(dev)
    ult = model.ultimate_.sum("origin").to_frame(keepdims=True)
    ult = ult.groupby("triangle_id")[ult.columns[-1]].sum()
    se = model.total_mack_std_err_["CumPaidLoss"]
    se.index = [i[0] if isinstance(i, tuple) else i for i in se.index]
    return pd.DataFrame({"ultimate": ult, "mack_se": se})


def test_sample_spans_lines(sample):
    assert len(sample) == SAMPLE_SIZE
    assert len({t.split(":")[0] for t in sample}) >= 5


def test_ultimates_and_standard_errors_match(warehouse, sample, reference):
    sql = warehouse.sql(
        "select triangle_id, ultimate, mack_se from fct_reserve_estimate where list_contains($ids, triangle_id)",
        params={"ids": sample},
    ).fetchall()
    assert len(sql) == len(sample)
    for triangle_id, ultimate, se in sql:
        ref = reference.loc[triangle_id]
        assert ultimate == pytest.approx(ref["ultimate"], rel=1e-9), triangle_id
        assert se == pytest.approx(ref["mack_se"], rel=1e-6), triangle_id
