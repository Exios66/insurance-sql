"""The pre-registered decision rule and the paired cluster bootstrap behind it."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from export_results import (  # noqa: E402
    _cluster_ci, _cluster_resamples, _holm_two, _m3b_wording, _mean, _two_sided_p, _wording,
)


@pytest.mark.parametrize("d_ci,s_ci,want", [
    ([0.1, 0.3], [0.45, 0.62], "better"),               # D above 0, share not against it
    ([0.1, 0.3], [0.30, 0.45], "mixed"),                # D above 0, share entirely below 50%
    ([-0.3, -0.1], [0.40, 0.55], "worse"),
    ([-0.3, -0.1], [0.55, 0.70], "mixed"),
    ([-0.1, 0.2], [0.10, 0.20], "not distinguishable"),  # D contains 0: the share cannot rescue it
])
def test_wording_follows_the_preregistered_rule(d_ci, s_ci, want):
    assert _wording(d_ci, s_ci) == want


def test_m3b_p_value_uses_the_resample_counts():
    # three draws at or below zero out of four: (1+3)/(4+1) = 0.8, times 2, capped at 1
    assert _two_sided_p([0.2, -0.1, 0.0, -0.3]) == 1
    # one of four is <= 0 and none is >= 0 except we need the other tail too
    assert _two_sided_p([0.2, 0.4, 0.1, -0.3]) == pytest.approx(2 * (1 + 1) / 5)


def test_holm_adjusts_only_the_two_exploratory_contrasts():
    smaller, larger = _holm_two(0.01, 0.04)
    assert smaller == pytest.approx(0.02)
    assert larger == pytest.approx(0.04)
    # the larger raw p is pulled up to twice the smaller one
    smaller, larger = _holm_two(0.03, 0.04)
    assert (smaller, larger) == pytest.approx((0.06, 0.06))
    # order follows the arguments, not the size
    first, second = _holm_two(0.04, 0.01)
    assert (first, second) == pytest.approx((0.04, 0.02))
    assert _holm_two(0.6, 0.7) == (1, 1)


@pytest.mark.parametrize("d_value,holm_p,s_ci,want", [
    (0.2, 0.04, [0.40, 0.60], "better"),
    (-0.2, 0.04, [0.40, 0.60], "worse"),
    (0.2, 0.04, [0.20, 0.40], "mixed"),
    (-0.2, 0.04, [0.60, 0.70], "mixed"),
    (0.2, 0.05, [0.60, 0.80], "not distinguishable"),
    (0.0, 0.01, [0.60, 0.80], "not distinguishable"),
])
def test_m3b_wording_follows_holm_and_the_share_gate(d_value, holm_p, s_ci, want):
    assert _m3b_wording(d_value, holm_p, s_ci) == want


def test_cluster_resamples_keep_a_company_together_and_skip_absent_ones():
    books = [(1, 1.0), (1, 1.0), (2, 0.0), (3, 0.0)]
    resamples = _cluster_resamples([c for c, _ in books])
    out = _cluster_ci(books, _mean, resamples)
    assert out["value"] == 0.5
    # each resample draws whole companies: company 1 brings both its books every time
    for companies, d in zip(resamples, out["draws"]):
        n1 = companies.count(1)
        assert d == pytest.approx(2 * n1 / (2 * n1 + len(companies) - n1))
    # a subset without company 1 must not borrow its values
    subset = _cluster_ci([b for b in books if b[0] != 1], _mean, resamples)
    assert set(subset["draws"]) == {0.0}
