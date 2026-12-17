"""The SQL statistical functions against reference implementations."""
import math

import numpy as np
import pytest
from scipy import stats


def test_norm_cdf_accuracy(warehouse):
    grid = np.linspace(-6, 6, 241)
    got = warehouse.sql("select norm_cdf(z) from unnest($g) t(z)", params={"g": grid.tolist()}).fetchall()
    worst = max(abs(g[0] - 0.5 * (1 + math.erf(z / math.sqrt(2)))) for g, z in zip(got, grid))
    assert worst < 2e-7   # Abramowitz & Stegun 7.1.26 bound is 1.5e-7


@pytest.mark.parametrize("mean,sd", [(100.0, 10.0), (1e6, 4e5), (50.0, 60.0)])
def test_lognorm_cdf_matches_scipy(warehouse, mean, sd):
    sigma = math.sqrt(math.log(1 + (sd / mean) ** 2))
    mu = math.log(mean) - 0.5 * sigma ** 2
    xs = (mean * np.array([0.2, 0.5, 0.9, 1.0, 1.1, 1.5, 3.0])).tolist()
    got = [r[0] for r in warehouse.sql(
        "select lognorm_cdf(x, $m, $s) from unnest($xs) with ordinality t(x, i) order by i",
        params={"xs": xs, "m": mean, "s": sd}).fetchall()]
    want = stats.lognorm.cdf(xs, s=sigma, scale=math.exp(mu))
    assert np.allclose(got, want, atol=2e-7)


def test_lognorm_cdf_is_zero_at_or_below_zero(warehouse):
    assert warehouse.sql("select lognorm_cdf(0, 10, 2), lognorm_cdf(-5, 10, 2)").fetchall()[0] == (0.0, 0.0)
