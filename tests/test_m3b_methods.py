"""M3b's methods against independent references (preregistration/m3b-implementation-notes.md,
"Look-ahead and verification").

- The BF a priori and sigma, recomputed in pandas straight from the raw CSV.
- Point BF and Cape Cod, and reported-incurred chain-ladder with Mack's standard error,
  against chainladder, fed from the raw CSV.
- BF, Cape Cod and the matched chain-ladder bootstrap, draw for draw, against the Python
  reference in odp_reference.py, on the same books as the CL-ODP check.
- The a-priori normals, and the matched CL-ODP's agreement with the published one.
"""
import math

import chainladder as cl
import numpy as np
import pandas as pd
import pytest
from scipy import stats

import odp_reference as ref
from conftest import RAW
from test_cas_triangles_match_chainladder import SAMPLE_SIZE as CL_SAMPLE_SIZE
from test_odp_bootstrap import _sample_books, _triangle

VALUATION_YEAR = 2007
DECAY = 0.75            # dbt var cape_cod_decay
MATURE_LAST_YEAR = 2002  # dbt var bf_mature_last_year
MIN_OTHER_BOOKS = 10     # dbt var bf_min_other_books


@pytest.fixture(scope="module")
def raw():
    df = pd.read_csv(RAW)
    df["triangle_id"] = df["LOB"].str.strip().str.lower() + ":" + df["GRCODE"].astype(str)
    df["lob"] = df["LOB"].str.strip().str.lower()
    return df[df["AccidentYear"] + df["DevelopmentLag"] - 1 <= VALUATION_YEAR]


def _chain_ladder_ultimates(book: pd.DataFrame) -> dict[int, float]:
    """Volume-weighted chain-ladder ultimate per accident year, from known cells."""
    c = book.pivot(index="AccidentYear", columns="DevelopmentLag", values="CumPaidLoss").sort_index()
    lags = sorted(c.columns)
    f = {}
    for k in lags[:-1]:
        both = c[k].notna() & c[k + 1].notna()
        f[k] = c.loc[both, k + 1].sum() / c.loc[both, k].sum()
    out = {}
    for year, row in c.iterrows():
        latest = max(k for k in lags if not math.isnan(row[k]))
        out[year] = row[latest] * math.prod(f[k] for k in lags[:-1] if k >= latest)
    return out


@pytest.fixture(scope="module")
def pandas_apriori(warehouse, raw):
    rules = warehouse.sql(
        "select triangle_id, passes_quality, is_estimable from int_quality__triangle_rules").df()
    pool_ids = set(rules.loc[rules.passes_quality, "triangle_id"])
    targets = pool_ids  # BF needs a positive premium: the books that pass every rule
    premium = (raw.sort_values("DevelopmentLag").groupby(["triangle_id", "AccidentYear"])["EarnedPremNet"]
               .first())
    meta = raw.groupby("triangle_id")[["lob", "GRCODE"]].first()
    rows = []
    for tid, book in raw[raw["triangle_id"].isin(pool_ids)].groupby("triangle_id"):
        for year, ult in _chain_ladder_ultimates(book).items():
            rows.append((tid, meta.at[tid, "lob"], meta.at[tid, "GRCODE"], year, ult, premium[(tid, year)]))
    pool = pd.DataFrame(rows, columns=["triangle_id", "lob", "company", "year", "ultimate", "premium"])
    pool["lr"] = pool["ultimate"] / pool["premium"]
    pool["line_median"] = pool.groupby(["lob", "year"])["lr"].transform("median")
    pool["abs_r"] = (np.log(pool["lr"]) - np.log(pool["line_median"])).abs()
    sigma_line = 1.4826 * pool.groupby("lob")["abs_r"].median()
    sigma_mature = 1.4826 * pool[pool["year"] <= MATURE_LAST_YEAR].groupby("lob")["abs_r"].median()
    sigma_all = 1.4826 * pool["abs_r"].median()
    totals = pool.groupby("triangle_id").agg(lob=("lob", "first"), company=("company", "first"),
                                             u=("ultimate", "sum"), p=("premium", "sum"))
    totals["lr"] = totals["u"] / totals["p"]
    out = {}
    for tid in targets:
        lob, company = meta.at[tid, "lob"], meta.at[tid, "GRCODE"]
        others = pool[(pool["lob"] == lob) & (pool["company"] != company)]
        n_other = others["triangle_id"].nunique()
        other_totals = totals[(totals["lob"] == lob) & (totals["company"] != company)]
        for year in range(1998, VALUATION_YEAR + 1):
            line = others.loc[others["year"] == year, "lr"]
            # Notes: if no other book in the line qualifies, the median is over every
            # line's other books. The single-ratio sensitivity has no such fallback.
            elr0 = (line.median() if len(line)
                    else pool.loc[(pool["year"] == year) & (pool["company"] != company), "lr"].median())
            out[(tid, year)] = {
                "elr0": elr0,
                "elr0_single": other_totals["lr"].median() if len(other_totals) else None,
                "sigma": sigma_all if n_other < MIN_OTHER_BOOKS else sigma_line[lob],
                "sigma_mature": sigma_mature[lob],
                "premium": premium[(tid, year)],
            }
    return out


def test_apriori_matches_pandas(warehouse, pandas_apriori):
    sql = warehouse.sql("""select triangle_id, accident_year, elr0, elr0_single, sigma, sigma_mature, premium
                           from int_bf__apriori""").fetchall()
    assert len(sql) == len(pandas_apriori)
    for tid, year, *values in sql:
        expect = pandas_apriori[(tid, year)]
        for name, got in zip(["elr0", "elr0_single", "sigma", "sigma_mature", "premium"], values):
            if expect[name] is None:
                assert got is None, (tid, year, name)
            else:
                assert got == pytest.approx(expect[name], rel=1e-9), (tid, year, name)


@pytest.fixture(scope="module")
def cl_sample(warehouse):
    """The books of the existing chainladder check (every k-th scored book)."""
    ids = [r[0] for r in warehouse.sql(
        "select triangle_id from fct_reserve_backtest where is_scored order by triangle_id").fetchall()]
    step = max(1, len(ids) // CL_SAMPLE_SIZE)
    return ids[::step][:CL_SAMPLE_SIZE]


def _cl_triangle(raw, ids, columns):
    return cl.Triangle(raw[raw["triangle_id"].isin(ids)], origin="AccidentYear",
                       development="DevelopmentYear", columns=columns, index=["triangle_id"],
                       cumulative=True)


def _by_origin(tri) -> dict:
    frame = tri.to_frame(keepdims=True).reset_index()
    value = frame.columns[-1]
    return {(r["triangle_id"], pd.Timestamp(r["origin"]).year): r[value] for _, r in frame.iterrows()}


def test_point_bf_and_cape_cod_match_chainladder(warehouse, raw, cl_sample):
    prior = warehouse.sql(f"""select triangle_id, accident_year, elr0 from int_bf__apriori
                              where list_contains($ids, triangle_id)""", params={"ids": cl_sample}).df()
    data = raw[raw["triangle_id"].isin(cl_sample)].merge(
        prior, left_on=["triangle_id", "AccidentYear"], right_on=["triangle_id", "accident_year"])
    data["Exposure"] = data["EarnedPremNet"] * data["elr0"]
    tri = _cl_triangle(data, cl_sample, ["CumPaidLoss", "EarnedPremNet", "Exposure"])
    dev = cl.Development().fit_transform(tri["CumPaidLoss"])
    bf = cl.BornhuetterFerguson(apriori=1.0).fit(dev, sample_weight=tri["Exposure"].latest_diagonal)
    cc = cl.CapeCod(decay=DECAY, trend=0).fit(dev, sample_weight=tri["EarnedPremNet"].latest_diagonal)
    bf_ult, cc_ult = _by_origin(bf.ultimate_), _by_origin(cc.ultimate_)
    sql = warehouse.sql("""select triangle_id, accident_year, bf_ultimate, cc_ultimate
                           from fct_reserve_point_methods where list_contains($ids, triangle_id)""",
                        params={"ids": cl_sample}).fetchall()
    assert len(sql) == 10 * len(cl_sample)
    for tid, year, bf_u, cc_u in sql:
        assert bf_u == pytest.approx(bf_ult[(tid, year)], rel=1e-9), (tid, year, "bf")
        assert cc_u == pytest.approx(cc_ult[(tid, year)], rel=1e-9), (tid, year, "cc")


def test_reported_incurred_matches_chainladder(warehouse, raw, cl_sample):
    eligible = [r[0] for r in warehouse.sql(
        "select triangle_id from fct_reserve_incurred_estimate where list_contains($ids, triangle_id)",
        params={"ids": cl_sample}).fetchall()]
    assert len(eligible) >= CL_SAMPLE_SIZE - 2
    data = raw[raw["triangle_id"].isin(eligible)].copy()
    data["Reported"] = data["IncurredLosses"] - data["BulkLoss"]
    tri = _cl_triangle(data, eligible, ["Reported"])
    dev = cl.Development(sigma_interpolation="mack").fit_transform(tri)
    model = cl.MackChainladder().fit(dev)
    ult = model.ultimate_.sum("origin").to_frame(keepdims=True)
    ult = ult.groupby("triangle_id")[ult.columns[-1]].sum()
    se = model.total_mack_std_err_["Reported"]
    se.index = [i[0] if isinstance(i, tuple) else i for i in se.index]
    sql = warehouse.sql("""select triangle_id, ultimate, mack_se from fct_reserve_incurred_estimate
                           where list_contains($ids, triangle_id)""", params={"ids": eligible}).fetchall()
    for tid, ultimate, mack_se in sql:
        assert ultimate == pytest.approx(ult[tid], rel=1e-9), tid
        assert mack_se == pytest.approx(se[tid], rel=1e-6), tid


def test_matched_cl_odp_equals_the_published_draws(warehouse):
    """On every candidate both draw sets keep, the reserve is the same (same streams)."""
    shared, differ = warehouse.sql("""
        select count(*), count(*) filter (where abs(a.reserve - b.reserve) > 1e-9 * greatest(abs(a.reserve), 1))
        from int_bootstrap__cl_usable_draws as a
        inner join int_bootstrap__reserve_draws as b using (triangle_id, replicate, draw)""").fetchall()[0]
    assert shared > 0.99 * warehouse.sql("select count(*) from int_bootstrap__cl_usable_draws").fetchall()[0][0]
    assert differ == 0


def test_every_method_keeps_its_draws(warehouse):
    n_draws = warehouse.sql("select max(kept_rank) from int_bootstrap__reserve_draws").fetchall()[0][0]
    rows = warehouse.sql("""select method, replicate, count(*), min(n_draws), max(n_draws)
                            from fct_reserve_methods group by method, replicate""").fetchall()
    books = warehouse.sql("select count(*) from int_bf__apriori where accident_year = 2007").fetchall()[0][0]
    single = warehouse.sql("""select count(*) from int_bf__apriori
                              where accident_year = 2007 and elr0_single is not null""").fetchall()[0][0]
    assert {(m, r) for m, r, *_ in rows} == {
        ("cl_usable", 1), ("cl_usable", 2), ("bf", 1), ("bf", 2), ("cc", 1), ("cc", 2),
        ("bf_single_lr", 1), ("bf_mature_sigma", 1), ("cc_decay_1", 1)}
    for method, rep, n_books, lo, hi in rows:
        expect = single if method == "bf_single_lr" else books
        assert n_books == expect and lo == hi == n_draws, (method, rep)


def test_prior_normals_are_standard_normal(warehouse):
    z = [r[0] for r in warehouse.sql("""
        select sqrt(-2 * ln(rng_uniform(h, 0))) * cos(2 * pi() * rng_uniform(h, 1))
        from (select rng_hash(20071231, 'bf_prior', 'ks:test', 1, d, 0) as h from range(1, 200001) as t(d))
    """).fetchall()]
    assert stats.kstest(z, "norm").pvalue > 0.001


def test_method_draws_match_the_python_reference(warehouse):
    """Draw for draw on the CL-ODP check's books, replicate 1: which candidates are kept,
    and every method's mean and reserve."""
    n_draws = warehouse.sql("select max(usable_rank) from int_bootstrap__usable_draws").fetchall()[0][0]
    with_prior = {r[0] for r in warehouse.sql("select distinct triangle_id from int_bf__apriori").fetchall()}
    # the CL-ODP check's books that BF runs on, plus the three with the most candidates
    # replaced for a factor <= 0, so the replacement rule is always exercised
    most_replaced = [r[0] for r in warehouse.sql("""
        select triangle_id from fct_reserve_methods where method = 'bf' and replicate = 1
        order by n_nonpositive_factor desc, triangle_id limit 3""").fetchall()]
    books = sorted({t for t in _sample_books(warehouse) if t in with_prior} | set(most_replaced))
    assert len(books) >= 20
    replaced = warehouse.sql("""select count(*) from fct_reserve_methods
                                where method = 'bf' and replicate = 1 and n_nonpositive_factor > 0
                                  and list_contains($ids, triangle_id)""", params={"ids": books}).fetchall()[0][0]
    assert replaced >= 3
    for tid in books:
        years, c = _triangle(warehouse, tid)
        fit = ref.fit(c)
        prior = warehouse.sql(f"""select accident_year, premium, elr0, elr0_single, sigma, sigma_mature
                                  from int_bf__apriori where triangle_id = '{tid}' order by accident_year""").df()
        book_prior = {"elr0": list(prior["elr0"]), "elr0_single": prior["elr0_single"].iloc[0],
                      "sigma": prior["sigma"].iloc[0], "sigma_mature": prior["sigma_mature"].iloc[0]}
        premium = list(prior["premium"])
        sql = {}
        for method, d, m, r in warehouse.sql(f"""
                select method, draw, mean_reserve, reserve from int_bootstrap__method_draws
                where triangle_id = '{tid}' and replicate = 1
                union all
                select 'cl_usable', draw, mean_reserve, reserve from int_bootstrap__cl_usable_draws
                where triangle_id = '{tid}' and replicate = 1""").fetchall():
            sql.setdefault(d, {})[method] = (m, r)
        kept, d = 0, 0
        while kept < n_draws:
            d += 1
            pseudo, f = ref.pseudo_refit(c, years, fit, tid, 1, d)
            assert ref.is_usable(f) == (d in sql), (tid, d)
            if d not in sql:
                continue
            kept += 1
            expected = ref.method_draws(pseudo, f, fit, years, premium, book_prior, tid, 1, d, DECAY)
            cl_draw = ref.draw(c, years, fit, tid, 1, d)
            expected["cl_usable"] = {"mean_reserve": cl_draw["mean_reserve"],
                                     "scale": cl_draw["pos"] + cl_draw["neg"], "reserve": cl_draw["reserve"]}
            assert set(sql[d]) == set(expected), (tid, d)
            for method, e in expected.items():
                m, r = sql[d][method]
                scale = max(e["scale"], 1.0)
                assert abs(e["mean_reserve"] - m) <= 1e-9 * scale, (tid, d, method)
                assert abs(e["reserve"] - r) <= 1e-9 * max(scale, abs(r)), (tid, d, method)
        assert max(sql) == d
