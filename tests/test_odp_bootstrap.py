"""The SQL ODP bootstrap against an independent Python reference and the literature."""
import math

import numpy as np
import pytest
from scipy import stats

import odp_reference as ref

GENINS = "reference:genins"
GENINS_CL_RESERVE = 18_680_856        # Mack (1993); reproduced by assert_reproduces_mack_1993
ANALYTIC_ODP_PREDICTION_ERROR = 2_945_646   # England & Verrall (1999), quasi-Poisson GLM
SAMPLE_SIZE = 25   # CAS books compared draw for draw (quoted on the published page)


def _triangle(con, tid):
    cells = con.sql(f"""select accident_year, dev_lag, paid_cumulative
                        from int_reserving__known_cells where triangle_id = '{tid}'""").fetchall()
    return ref.to_matrix(cells)


def _sample_books(con, n=SAMPLE_SIZE):
    """Every k-th estimable CAS book in triangle_id order, plus the books with the most
    degenerate draws, so the edge cases are always covered."""
    ids = [r[0] for r in con.sql("""select triangle_id from int_bootstrap__books
                                    where triangle_id <> 'reference:genins' order by triangle_id""").fetchall()]
    worst = [r[0] for r in con.sql("""select triangle_id from fct_reserve_odp where replicate = 1
                                      order by degenerate_share desc, triangle_id limit 3""").fetchall()]
    step = max(1, len(ids) // (n - len(worst)))
    return sorted(set(ids[::step][: n - len(worst)] + worst))


def test_sql_rng_matches_python(warehouse):
    rows = warehouse.sql("""
        select d, rng_uniform(h, 0), rng_uniform(h, 1), rng_uniform(h, 2)
        from (select d, rng_hash(20071231, 'resid', 'ppauto:1', 1, d, '2001.3') as h
              from range(1, 200) t(d))""").fetchall()
    for d, *u in rows:
        assert tuple(u) == ref.uniforms(20071231, "resid", "ppauto:1", 1, d, "2001.3")


def test_uniforms_are_uniform_and_streams_uncorrelated(warehouse):
    n = 1_000_000
    u = np.array(warehouse.sql(f"""
        select rng_uniform(rng_hash(20071231, 'resid', 'x', 1, i, 'c'), 0),
               rng_uniform(rng_hash(20071231, 'gamma_pos', 'x', 1, i, 1), 0),
               rng_uniform(rng_hash(20071231, 'resid', 'x', 1, i, 'c'), 1)
        from range({n}) t(i) order by i""").fetchall())
    assert 0 < u.min() and u.max() < 1
    for k in range(3):
        assert stats.kstest(u[:, k], "uniform").pvalue > 0.001
    assert abs(np.corrcoef(u[:, 0], u[:, 1])[0, 1]) < 0.005   # two streams, same key otherwise
    assert abs(np.corrcoef(u[:, 0], u[:, 2])[0, 1]) < 0.005   # two fields of one digest


def test_tiny_gamma_shapes_give_zero_not_an_error():
    # Gamma(1e-6) has nearly all its mass below 1e-300: U^(1/a) underflows to 0, which
    # is correct in distribution
    draws = [ref.gamma_unit(1e-6, 1, "gamma_test", "x", 1, d) for d in range(1000)]
    assert all(g is not None and 0 <= g < 1e-3 for g in draws)


@pytest.mark.parametrize("shape", [0.01, 0.05, 0.7, 1.0, 3.7, 250.0])
def test_python_gamma_sampler_matches_scipy(shape):
    draws = [ref.gamma_unit(shape, 1, "gamma_test", "x", 1, d) for d in range(20_000)]
    assert None not in draws
    assert stats.kstest(draws, "gamma", args=(shape,)).pvalue > 0.001


def test_sql_draws_match_the_python_reference(warehouse):
    """Draw for draw, on Taylor-Ashe (both replicates) and SAMPLE_SIZE CAS books."""
    n_draws, n_candidates = warehouse.sql(
        "select max(kept_rank), max(draw) from int_bootstrap__reserve_draws").fetchall()[0]
    checks = [(GENINS, 1), (GENINS, 2)] + [(t, 1) for t in _sample_books(warehouse)]
    for tid, rep in checks:
        years, c = _triangle(warehouse, tid)
        fit = ref.fit(c)
        phi = warehouse.sql(f"select phi from int_bootstrap__books where triangle_id = '{tid}'").fetchall()[0][0]
        assert math.isclose(phi, fit["phi"], rel_tol=1e-9)
        sql = {d: (m, r) for d, m, r in warehouse.sql(f"""
            select draw, mean_reserve, reserve from int_bootstrap__reserve_draws
            where triangle_id = '{tid}' and replicate = {rep}""").fetchall()}
        kept = 0
        for d in range(1, 2 * n_draws + 1):
            out = ref.draw(c, years, fit, tid, rep, d)
            # a degenerate candidate is replaced by the next; only the first n_draws count
            expect_kept = not out["degenerate"] and kept < n_draws
            assert expect_kept == (d in sql), (tid, rep, d)
            if expect_kept:
                kept += 1
                m, r = sql[d]
                # scale of the quantities that are subtracted, so near-cancellation is fair
                scale = max(out["pos"] + out["neg"], 1.0)
                assert abs(out["mean_reserve"] - m) <= 1e-9 * scale, (tid, rep, d)
                assert abs(out["reserve"] - r) <= 1e-9 * max(scale, abs(r)), (tid, rep, d)
        assert kept == len(sql)


def test_taylor_ashe_against_the_analytic_odp_model(warehouse):
    """10,000 draws of the reference (equal to the SQL draw for draw, tested above)
    against the closed-form quasi-Poisson GLM of England & Verrall (1999)."""
    years, c = _triangle(warehouse, GENINS)
    analytic = ref.odp_analytic(c)
    assert round(analytic["reserve"]) == GENINS_CL_RESERVE
    assert round(analytic["prediction_error"]) == ANALYTIC_ODP_PREDICTION_ERROR
    fit = ref.fit(c)
    draws = [ref.draw(c, years, fit, GENINS, 1, d) for d in range(1, 10_001)]
    reserves = np.array([o["reserve"] for o in draws if not o["degenerate"]])
    parameter_only = np.array([o["mean_reserve"] for o in draws if not o["degenerate"]])
    assert len(reserves) == 10_000
    assert abs(reserves.mean() / GENINS_CL_RESERVE - 1) < 0.02
    assert abs(reserves.std(ddof=1) / ANALYTIC_ODP_PREDICTION_ERROR - 1) < 0.08
    # without process variance, against the GLM's parameter error alone (2,774,000)
    assert abs(parameter_only.std(ddof=1) / analytic["parameter_error"] - 1) < 0.08


def test_warehouse_summary_matches_its_draws(warehouse):
    got = warehouse.sql(f"""
        select o.mean_reserve, o.reserve_p02_5, o.reserve_p97_5, o.n_draws
        from fct_reserve_odp o where triangle_id = '{GENINS}' and replicate = 1""").fetchall()[0]
    r = np.array([x[0] for x in warehouse.sql(f"""
        select reserve from int_bootstrap__reserve_draws
        where triangle_id = '{GENINS}' and replicate = 1""").fetchall()])
    assert got[3] == len(r)
    assert np.allclose(got[:3], [r.mean(), np.quantile(r, 0.025), np.quantile(r, 0.975)], rtol=1e-12)


def test_degenerate_count_covers_only_the_candidates_used(warehouse):
    """A degenerate candidate after the last kept draw was never used, so it is not
    counted (n_degenerate reports draws that were replaced)."""
    bad = warehouse.sql("""
        with used as (
            select triangle_id, replicate, max(draw) as last_kept
            from int_bootstrap__reserve_draws group by all
        ),
        counted as (
            select f.triangle_id, f.replicate, count(distinct f.draw) as n
            from int_bootstrap__draw_factors f
            join used u using (triangle_id, replicate)
            where f.is_degenerate and f.draw <= u.last_kept
            group by all
        )
        select o.triangle_id, o.replicate, o.n_degenerate, coalesce(c.n, 0)
        from fct_reserve_odp o
        left join counted c using (triangle_id, replicate)
        where o.n_degenerate <> coalesce(c.n, 0)""").fetchall()
    assert not bad, bad[:5]
