"""The pre-registered decision rule and the paired cluster bootstrap behind it."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from export_results import _cluster_ci, _cluster_resamples, _mean, _wording  # noqa: E402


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
