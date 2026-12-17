"""The Taylor-Ashe triangle, through the production models, against the chainladder package."""
import chainladder as cl
import pytest


@pytest.fixture(scope="module")
def reference():
    # Mack's own rule for extrapolating the last sigma, as in the 1993 paper.
    tri = cl.load_sample("genins")
    dev = cl.Development(sigma_interpolation="mack").fit_transform(tri)
    model = cl.MackChainladder().fit(dev)
    summary = model.summary_.to_frame().fillna(0.0)
    return summary, float(model.total_mack_std_err_.values.ravel()[0])


def test_each_accident_year_matches(warehouse, reference):
    summary, _ = reference
    sql = warehouse.sql("""
        select accident_year, ultimate, mack_se from fct_reserve_by_accident_year
        where triangle_id = 'reference:genins' order by accident_year""").fetchall()
    assert len(sql) == len(summary) == 10
    for (year, ultimate, se), (_, ref) in zip(sql, summary.iterrows()):
        assert ultimate == pytest.approx(ref["Ultimate"], rel=1e-12), year
        assert se == pytest.approx(ref["Mack Std Err"], rel=1e-9, abs=1e-6), year


def test_total_matches_paper_and_package(warehouse, reference):
    _, ref_total_se = reference
    ultimate, se = warehouse.sql("""
        select ultimate, mack_se from fct_reserve_estimate
        where triangle_id = 'reference:genins'""").fetchall()[0]
    assert round(ultimate) == 53_038_946      # Mack (1993)
    assert round(se) == 2_447_095            # Mack (1993)
    assert se == pytest.approx(ref_total_se, rel=1e-9)
