"""M3b's methods against independent references (preregistration, M3b and Amendment 1).

- The a priori, its sigma and Cape Cod's loss ratios, recomputed with pandas from the
  raw CSV and chainladder's chain-ladder, with no SQL in the path.
- Point Bornhuetter-Ferguson and Cape Cod reserves against chainladder's own methods.
- Every bootstrap draw of every method against a Python reference written from the
  pre-registration, on a sample of books.
- Reported-incurred chain-ladder and Mack against chainladder; the carried reserve
  against the raw file.
"""
import chainladder as cl
import numpy as np
import pandas as pd
import pytest

import methods_reference as mref
import odp_reference as odp
from conftest import RAW

VALUATION_YEAR = 2007
SAMPLE_SIZE = 30      # books compared with chainladder
DRAW_SAMPLE_SIZE = 8  # books compared draw for draw, every method
METHODS = ["paid_bf_odp", "paid_bf_odp_line_lr", "paid_cc_odp", "paid_cc_odp_decay1"]


@pytest.fixture(scope="module")
def raw():
    df = pd.read_csv(RAW)
    df["triangle_id"] = df["LOB"].str.strip().str.lower() + ":" + df["GRCODE"].astype(str)
    df["lob"] = df["LOB"].str.strip().str.lower()
    return df


@pytest.fixture(scope="module")
def quality_books(warehouse):
    return [r[0] for r in warehouse.sql(
        "select triangle_id from int_quality__triangle_rules where passes_quality order by triangle_id").fetchall()]


def _every_kth(ids, n):
    step = max(1, len(ids) // n)
    return ids[::step][:n]


def _triangle(known: pd.DataFrame, column: str) -> cl.Triangle:
    return cl.Triangle(known, origin="AccidentYear", development="DevelopmentYear",
                       columns=[column], index=["triangle_id"], cumulative=True)


def _exposure(frame: pd.DataFrame, column: str) -> cl.Triangle:
    """A one-development exposure triangle (one value per book and accident year)."""
    f = frame[["triangle_id", "AccidentYear", column]].copy()
    f["DevelopmentYear"] = VALUATION_YEAR
    return cl.Triangle(f, origin="AccidentYear", development="DevelopmentYear",
                       columns=[column], index=["triangle_id"], cumulative=True)


@pytest.fixture(scope="module")
def independent_apriori(raw, quality_books):
    """The pre-registered a priori, sigma and Cape Cod loss ratios, from pandas and
    chainladder alone."""
    known = raw[raw["triangle_id"].isin(quality_books) & (raw["DevelopmentYear"] <= VALUATION_YEAR)]
    tri = _triangle(known, "CumPaidLoss")
    model = cl.Chainladder().fit(cl.Development().fit_transform(tri))
    ult = model.ultimate_.to_frame(keepdims=True).reset_index()
    ult = ult.rename(columns={"origin": "AccidentYear", "CumPaidLoss": "ultimate"})
    ult["AccidentYear"] = pd.to_datetime(ult["AccidentYear"]).dt.year
    latest = tri.latest_diagonal.to_frame(keepdims=True).reset_index()
    latest = latest.rename(columns={"origin": "AccidentYear", "CumPaidLoss": "paid_to_date"})
    latest["AccidentYear"] = pd.to_datetime(latest["AccidentYear"]).dt.year
    lag1 = known[known["DevelopmentLag"] == 1][["triangle_id", "lob", "GRCODE", "AccidentYear", "EarnedPremNet"]]
    y = (lag1.merge(ult[["triangle_id", "AccidentYear", "ultimate"]], on=["triangle_id", "AccidentYear"])
             .merge(latest[["triangle_id", "AccidentYear", "paid_to_date"]], on=["triangle_id", "AccidentYear"]))
    y = y.rename(columns={"EarnedPremNet": "premium"})
    y["lr"] = y["ultimate"] / y["premium"]
    y["cdf"] = y["ultimate"] / y["paid_to_date"]

    # leave the company out, same line and accident year
    y["apriori"] = [
        y[(y["lob"] == r.lob) & (y["AccidentYear"] == r.AccidentYear) & (y["GRCODE"] != r.GRCODE)]["lr"].median()
        for r in y.itertuples()]
    books = y.groupby("triangle_id").agg(lob=("lob", "first"), GRCODE=("GRCODE", "first"),
                                          ult=("ultimate", "sum"), prem=("premium", "sum"))
    books["ratio"] = books["ult"] / books["prem"]
    books["line_lr"] = [books[(books["lob"] == b.lob) & (books["GRCODE"] != b.GRCODE)]["ratio"].median()
                        for b in books.itertuples()]
    y = y.merge(books[["line_lr"]], left_on="triangle_id", right_index=True)

    # sigma: deviations from the line-and-year median of log loss ratios
    y["dev"] = np.log(y["lr"]) - y.groupby(["lob", "AccidentYear"])["lr"].transform(lambda v: np.median(np.log(v)))
    pooled = 1.4826 * y["dev"].abs().median()
    by_line = 1.4826 * y.groupby("lob")["dev"].apply(lambda v: v.abs().median())
    n_books = books.groupby("lob").size()
    y["sigma"] = [pooled if n_books[r.lob] - 1 < 10 else by_line[r.lob] for r in y.itertuples()]

    def cape_cod(g, decay):
        g = g.sort_values("AccidentYear")
        return pd.Series(mref.cape_cod_loss_ratios(
            g["paid_to_date"].to_numpy(), g["premium"].to_numpy(), 1 / g["cdf"].to_numpy(), decay),
            index=g.index)

    y["cc"] = pd.concat([cape_cod(g, 0.75) for _, g in y.groupby("triangle_id")])
    y["cc1"] = pd.concat([cape_cod(g, 1.0) for _, g in y.groupby("triangle_id")])
    return y.set_index(["triangle_id", "AccidentYear"])


def test_apriori_and_cape_cod_match_an_independent_computation(warehouse, independent_apriori):
    sql = warehouse.sql("""
        select triangle_id, accident_year, premium, cl_ultimate, apriori_loss_ratio, line_loss_ratio,
               apriori_sigma, cc_loss_ratio, cc_loss_ratio_decay1
        from fct_reserve_apriori""").fetchall()
    assert len(sql) == len(independent_apriori)
    for tid, ay, prem, ult, apriori, line_lr, sigma, cc, cc1 in sql:
        ref = independent_apriori.loc[(tid, ay)]
        for got, want in [(prem, ref["premium"]), (ult, ref["ultimate"]), (apriori, ref["apriori"]),
                          (line_lr, ref["line_lr"]), (sigma, ref["sigma"]), (cc, ref["cc"]), (cc1, ref["cc1"])]:
            assert got == pytest.approx(want, rel=1e-9), (tid, ay)


def test_point_reserves_match_chainladder_bf_and_cape_cod(warehouse, raw, quality_books, independent_apriori):
    sample = _every_kth(quality_books, SAMPLE_SIZE)
    known = raw[raw["triangle_id"].isin(sample) & (raw["DevelopmentYear"] <= VALUATION_YEAR)]
    tri = cl.Development().fit_transform(_triangle(known, "CumPaidLoss"))
    y = independent_apriori.reset_index()
    y = y[y["triangle_id"].isin(sample)].copy()
    y["expected"] = y["premium"] * y["apriori"]
    bf = cl.BornhuetterFerguson(apriori=1.0).fit(tri, sample_weight=_exposure(y, "expected"))
    prem = _exposure(y, "premium")

    def ibnr(model):
        out = model.ibnr_.sum("origin").to_frame(keepdims=True)
        return out.groupby("triangle_id")[out.columns[-1]].sum()

    cc = ibnr(cl.CapeCod(decay=0.75, trend=0).fit(tri, sample_weight=prem))
    cc1 = ibnr(cl.CapeCod(decay=1.0, trend=0).fit(tri, sample_weight=prem))
    bf = ibnr(bf)
    rows = warehouse.sql("""
        select triangle_id, bf_reserve, cc_reserve, cc_decay1_reserve from fct_reserve_methods
        where list_contains($ids, triangle_id)""", params={"ids": sample}).fetchall()
    assert len(rows) == len(sample)
    for tid, b, c, c1 in rows:
        assert b == pytest.approx(bf[tid], rel=1e-9), tid
        assert c == pytest.approx(cc[tid], rel=1e-9), tid
        assert c1 == pytest.approx(cc1[tid], rel=1e-9), tid


def _draw_sample(con):
    ids = [r[0] for r in con.sql("select distinct triangle_id from fct_method_reserve_draws order by 1").fetchall()]
    worst = [r[0] for r in con.sql("""
        select o.triangle_id from fct_reserve_odp o semi join fct_reserve_apriori a using (triangle_id)
        where o.replicate = 1 order by o.degenerate_share desc, o.triangle_id limit 2""").fetchall()]
    rest = [t for t in ids if t not in worst]
    sample = sorted(_every_kth(rest, DRAW_SAMPLE_SIZE - len(worst)) + worst)
    assert len(sample) == DRAW_SAMPLE_SIZE
    return sample


def test_method_draws_match_the_python_reference(warehouse):
    """Draw for draw: every method on replicate 1, and BF and Cape Cod on replicate 2 for
    one book, on DRAW_SAMPLE_SIZE books."""
    books = _draw_sample(warehouse)
    checks = [(t, 1, METHODS) for t in books] + [(books[0], 2, ["paid_bf_odp", "paid_cc_odp"])]
    for tid, rep, methods in checks:
        cells = warehouse.sql(f"""select accident_year, dev_lag, paid_cumulative
                                  from int_reserving__known_cells where triangle_id = '{tid}'""").fetchall()
        years, c = odp.to_matrix(cells)
        fit = odp.fit(c)
        inputs = warehouse.sql(f"""
            select premium, apriori_loss_ratio, line_loss_ratio, apriori_sigma from fct_reserve_apriori
            where triangle_id = '{tid}' order by accident_year""").fetchall()
        premium = np.array([r[0] for r in inputs])
        apriori = np.array([r[1] for r in inputs])
        line_lr, sigma = inputs[0][2], inputs[0][3]
        kept = [r[0] for r in warehouse.sql(f"""select draw from int_bootstrap__reserve_draws
                    where triangle_id = '{tid}' and replicate = {rep} order by draw""").fetchall()]
        sql = {(m, d): (mean, r) for m, d, mean, r in warehouse.sql(f"""
            select method, draw, mean_reserve, reserve from fct_method_reserve_draws
            where triangle_id = '{tid}' and replicate = {rep}""").fetchall()}
        assert len(sql) == len(kept) * len(methods), (tid, rep)
        for d in kept:
            drawn = odp.pseudo_triangle(c, years, fit, tid, rep, d)
            assert drawn[1] is not None, (tid, rep, d)     # kept draws are never degenerate
            for m in methods:
                out = mref.method_draw(m, c, years, fit, tid, rep, d, premium, apriori, line_lr, sigma,
                                       drawn=drawn)
                mean, r = sql[(m, d)]
                scale = max(out["pos"] + out["neg"], 1.0)
                assert abs(out["mean_reserve"] - mean) <= 1e-9 * scale, (tid, rep, m, d)
                assert abs(out["reserve"] - r) <= 1e-9 * max(scale, abs(r)), (tid, rep, m, d)


def test_reported_incurred_chain_ladder_matches_chainladder(warehouse, raw):
    ids = [r[0] for r in warehouse.sql(
        "select triangle_id from fct_incurred_reserve_estimate order by triangle_id").fetchall()]
    sample = _every_kth(ids, SAMPLE_SIZE)
    known = raw[raw["triangle_id"].isin(sample) & (raw["DevelopmentYear"] <= VALUATION_YEAR)].copy()
    known["ReportedIncurred"] = known["IncurredLosses"] - known["BulkLoss"]
    dev = cl.Development(sigma_interpolation="mack").fit_transform(_triangle(known, "ReportedIncurred"))
    model = cl.MackChainladder().fit(dev)
    ult = model.ultimate_.sum("origin").to_frame(keepdims=True)
    ult = ult.groupby("triangle_id")[ult.columns[-1]].sum()
    se = model.total_mack_std_err_["ReportedIncurred"]
    se.index = [i[0] if isinstance(i, tuple) else i for i in se.index]
    rows = warehouse.sql("""select triangle_id, ultimate, mack_se from fct_incurred_reserve_estimate
                            where list_contains($ids, triangle_id)""", params={"ids": sample}).fetchall()
    assert len(rows) == len(sample)
    for tid, u, s in rows:
        assert u == pytest.approx(ult[tid], rel=1e-9), tid
        assert s == pytest.approx(se[tid], rel=1e-6), tid


def test_carried_reserve_matches_the_raw_file(warehouse, raw):
    diag = raw[raw["DevelopmentYear"] == VALUATION_YEAR]
    want = (diag["IncurredLosses"] - diag["CumPaidLoss"]).groupby(diag["triangle_id"]).sum()
    rows = warehouse.sql("select triangle_id, carried_reserve from fct_carried_reserve").fetchall()
    assert len(rows) > 300
    for tid, carried in rows:
        assert carried == pytest.approx(want[tid], rel=1e-12, abs=1e-9), tid
