"""A plain-Python reference for the Bornhuetter-Ferguson and Cape Cod draws.

Written from preregistration/m3-method-comparison.md (M3b and Amendment 1), not from the
SQL. It reuses the ODP reference's pseudo-triangles and uniforms, and must reproduce the
warehouse's fct_method_reserve_draws to floating-point precision. Unlike the SQL, it
adds up each future increment cell by cell.
"""
from __future__ import annotations

import math

import numpy as np

import odp_reference as odp

DECAY = 0.75


def developed_shares(f: np.ndarray) -> np.ndarray:
    """s[k] = 1 / CDF to lag 10 from lag k + 1 (0-based); s[-1] = 1."""
    cdf = np.append(np.cumprod(f[::-1])[::-1], 1.0)
    return 1 / cdf


def apriori_z(tid: str, rep: int, d: int, seed=odp.SEED) -> float:
    u0, u1, _ = odp.uniforms(seed, "bf_apriori", tid, rep, d, 0)
    return math.sqrt(-2 * math.log(u0)) * math.cos(2 * math.pi * u1)


def cape_cod_loss_ratios(diagonal: np.ndarray, premium: np.ndarray, s_latest: np.ndarray,
                         decay: float = DECAY) -> np.ndarray:
    """Gluck's Cape Cod: ELR_i = sum_j decay^|i-j| C_j / sum_j decay^|i-j| P_j s_j."""
    n = len(diagonal)
    out = np.empty(n)
    for i in range(n):
        w = np.array([decay ** abs(i - j) for j in range(n)])
        out[i] = (w * diagonal).sum() / (w * premium * s_latest).sum()
    return out


def method_draw(method: str, c: np.ndarray, years: list[int], fitted: dict, tid: str, rep: int,
                d: int, premium: np.ndarray, apriori: np.ndarray, line_lr: float, sigma: float,
                seed=odp.SEED, drawn=None) -> dict:
    """One draw of a premium-anchored method, on the ODP draw's pseudo-triangle. `drawn`
    is that draw's (pseudo-triangle, factors), if already made."""
    pseudo, f = drawn if drawn is not None else odp.pseudo_triangle(c, years, fitted, tid, rep, d, seed)
    if f is None:
        return {"degenerate": True}
    n_ay, lags = c.shape
    s = developed_shares(f)
    last = fitted["last"]
    if method in ("paid_bf_odp", "paid_bf_odp_line_lr"):
        lr = apriori if method == "paid_bf_odp" else np.full(n_ay, line_lr)
        expected_ultimate = premium * lr * math.exp(sigma * apriori_z(tid, rep, d, seed))
        streams = "bf"
    else:
        diagonal = np.array([pseudo[i, last[i]] for i in range(n_ay)])
        s_latest = np.array([s[last[i]] for i in range(n_ay)])
        decay = DECAY if method == "paid_cc_odp" else 1.0
        expected_ultimate = premium * cape_cod_loss_ratios(diagonal, premium, s_latest, decay)
        streams = "cc"
    pos = neg = mean = 0.0
    for i in range(n_ay):
        mean += expected_ultimate[i] * (1 - s[last[i]])
        for k in range(last[i], lags - 1):            # each future step, cell by cell
            inc = expected_ultimate[i] * (s[k + 1] - s[k])
            if inc > 0:
                pos += inc
            else:
                neg -= inc
    out = {"degenerate": False, "mean_reserve": mean, "pos": pos, "neg": neg}
    phi = fitted["phi"]
    if phi > 0:
        gp = odp.gamma_unit(pos / phi, seed, f"{streams}_gamma_pos", tid, rep, d)
        gn = odp.gamma_unit(neg / phi, seed, f"{streams}_gamma_neg", tid, rep, d)
        out["reserve"] = None if gp is None or gn is None else phi * (gp - gn)
    else:
        out["reserve"] = mean
    return out
