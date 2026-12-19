"""The pre-registered decision rule and the paired cluster bootstrap behind it."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from export_results import (  # noqa: E402
    _cluster_ci, _cluster_resamples, _exploratory_wording, _holm, _mean, _p_value, _wording)


@pytest.mark.parametrize("d_ci,s_ci,want", [
    ([0.1, 0.3], [0.45, 0.62], "better"),               # D above 0, share not against it
    ([0.1, 0.3], [0.30, 0.45], "mixed"),                # D above 0, share entirely below 50%
    ([-0.3, -0.1], [0.40, 0.55], "worse"),
    ([-0.3, -0.1], [0.55, 0.70], "mixed"),
    ([-0.1, 0.2], [0.10, 0.20], "not distinguishable"),  # D contains 0: the share cannot rescue it
])
def test_wording_follows_the_preregistered_rule(d_ci, s_ci, want):
    assert _wording(d_ci, s_ci) == want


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


def test_p_value_is_two_sided_and_counts_the_observed_draw():
    # 4000 draws all above 0: the smallest p-value the bootstrap can give, 2 / 4001
    assert _p_value([1.0] * 4000) == pytest.approx(2 / 4001)
    # half on each side: no evidence, capped at 1
    assert _p_value([-1.0] * 2000 + [1.0] * 2000) == 1.0
    # 100 of 4000 at or below zero
    assert _p_value([-1.0] * 100 + [1.0] * 3900) == pytest.approx(2 * 101 / 4001)


def test_holm_steps_down_and_stays_monotone():
    assert _holm({"E1": 0.01, "E2": 0.04}) == {"E1": 0.02, "E2": 0.04}
    assert _holm({"E1": 0.03, "E2": 0.02}) == {"E2": 0.04, "E1": 0.04}   # never below the step before
    assert _holm({"E1": 0.6, "E2": 0.9}) == {"E1": 1.0, "E2": 1.0}


@pytest.mark.parametrize("d,p_holm,s_ci,want", [
    (0.2, 0.01, [0.45, 0.60], "better"),
    (0.2, 0.01, [0.30, 0.45], "mixed"),              # the typical book points the other way
    (-0.2, 0.01, [0.40, 0.55], "worse"),
    (-0.2, 0.01, [0.52, 0.70], "mixed"),
    (0.2, 0.05, [0.60, 0.80], "not distinguishable"),  # Holm decides, not the share
])
def test_exploratory_wording_follows_holm_then_the_share_gate(d, p_holm, s_ci, want):
    assert _exploratory_wording(d, p_holm, s_ci) == want
