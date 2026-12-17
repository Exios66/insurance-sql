"""A plain-Python reference for the SQL ODP bootstrap.

It is written from the specification in preregistration/m3-method-comparison.md, not
from the SQL, and reads the same MD5-derived uniforms, so on any triangle it must
reproduce the warehouse's draws to floating-point precision. A second, independent
check (the analytic ODP prediction error) lives in odp_analytic().
"""
from __future__ import annotations

import hashlib
import math

import numpy as np

SEED = 20071231
FIELD_MASK = (1 << 42) - 1
GAMMA_CANDIDATES = 8
ZERO_TOLERANCE = 1e-9


def uniforms(*key) -> tuple[float, float, float]:
    """Three uniforms on (0, 1) from MD5 of the '|'-joined key, read as a little-endian
    128-bit integer and split into three 42-bit fields (DuckDB md5_number)."""
    text = "|".join(str(k) for k in key)
    x = int.from_bytes(hashlib.md5(text.encode()).digest(), "little")
    return tuple((((x >> (86 - 42 * k)) & FIELD_MASK) + 0.5) / 2 ** 42 for k in range(3))


def gamma_unit(shape: float, seed, stream: str, tid: str, rep: int, draw: int) -> float | None:
    """Gamma(shape, 1) by Marsaglia & Tsang (2000) with Box-Muller normals; shape < 1 is
    boosted to shape + 1 and multiplied by U^(1/shape). None if no candidate is accepted."""
    if shape <= 0:
        return 0.0
    a = shape if shape >= 1 else shape + 1
    d = a - 1 / 3
    c = 1 / math.sqrt(9 * d)
    for attempt in range(1, GAMMA_CANDIDATES + 1):
        u1, u2, u3 = uniforms(seed, stream, tid, rep, draw, attempt)
        z = math.sqrt(-2 * math.log(u1)) * math.cos(2 * math.pi * u2)
        v = (1 + c * z) ** 3
        if v > 0 and math.log(u3) < 0.5 * z * z + d - d * v + d * math.log(v):
            g = d * v
            break
    else:
        return None
    if shape < 1:
        u0 = uniforms(seed, stream, tid, rep, draw, 0)[0]
        g *= math.exp(math.log(u0) / shape)
    return g


def to_matrix(cells: list[tuple[int, int, float]]) -> tuple[list[int], np.ndarray]:
    """Known cumulative cells (accident_year, dev_lag, paid) -> (years, matrix) with NaN
    for unknown cells; lags are 1-based columns."""
    years = sorted({ay for ay, _, _ in cells})
    lags = max(lag for _, lag, _ in cells)
    m = np.full((len(years), lags), np.nan)
    for ay, lag, v in cells:
        m[years.index(ay), lag - 1] = v
    return years, m


def chain_ladder(c: np.ndarray) -> np.ndarray | None:
    """Volume-weighted factors f_k (k -> k+1); None if a denominator is not positive."""
    lags = c.shape[1]
    f = np.empty(lags - 1)
    for k in range(lags - 1):
        rows = ~np.isnan(c[:, k + 1])
        den = c[rows, k].sum()
        if den <= 0:
            return None
        f[k] = c[rows, k + 1].sum() / den
    return f


def latest_lag(c: np.ndarray) -> np.ndarray:
    return np.array([int(np.max(np.nonzero(~np.isnan(row))[0])) for row in c])  # 0-based


def fit(c: np.ndarray) -> dict:
    """Fitted increments, residuals, scale and the residual pool of the ODP model.
    Cells with no residual (fitted increment zero) keep a pseudo-increment of 0."""
    n_ay, lags = c.shape
    f = chain_ladder(c)
    cdf = np.append(np.cumprod(f[::-1])[::-1], 1.0)  # cdf[j]: lag j+1 -> lag 10
    last = latest_lag(c)
    fitted_cum = np.full(c.shape, np.nan)
    for i in range(n_ay):
        for j in range(last[i] + 1):
            fitted_cum[i, j] = c[i, last[i]] * cdf[last[i]] / cdf[j]
    inc = np.diff(np.nan_to_num(c, nan=0.0), prepend=0.0, axis=1)
    m = np.diff(np.nan_to_num(fitted_cum, nan=0.0), prepend=0.0, axis=1)
    known = ~np.isnan(c)
    # a fitted increment within 1e-9 of the book's largest counts as zero (a factor of
    # exactly 1 makes a whole column zero; rounding must not turn 1e-13 into a residual)
    zero_tol = ZERO_TOLERANCE * np.max(np.abs(m[known]))
    has_resid = known & (np.abs(m) > zero_tol)
    r = np.where(has_resid, (inc - m) / np.sqrt(np.abs(np.where(has_resid, m, 1.0))), np.nan)
    n = int(has_resid.sum())
    # one parameter per accident year and per development column that has any expected
    # payment, less one; a column expected to pay nothing estimates nothing
    p = n_ay + int(has_resid.any(axis=0).sum()) - 1
    phi = float(np.nansum(r ** 2) / (n - p))
    adj = r * math.sqrt(n / (n - p))
    cells = [(i, j) for i in range(n_ay) for j in range(lags) if has_resid[i, j]]
    tol = 1e-9 * np.nanmax(np.abs(r)) if n else 0.0
    pool_raw = [adj[i, j] for i, j in cells if abs(r[i, j]) >= tol]
    mean = sum(pool_raw) / len(pool_raw) if pool_raw else 0.0
    pool = [v - mean for v in pool_raw]
    return {"f": f, "m": m, "known": known, "has_resid": has_resid, "phi": phi,
            "n": n, "p": p, "pool": pool, "last": last}


def pseudo_refit(c: np.ndarray, years: list[int], fitted: dict, tid: str, rep: int, d: int,
                 seed=SEED) -> tuple[np.ndarray, np.ndarray | None]:
    """A candidate draw's cumulative pseudo-data and its refitted factors (None if the
    draw is degenerate)."""
    n_ay, lags = c.shape
    m, pool = fitted["m"], fitted["pool"]
    pseudo_inc = np.zeros(c.shape)
    for i in range(n_ay):
        for j in range(lags):
            if fitted["has_resid"][i, j] and pool:
                u = uniforms(seed, "resid", tid, rep, d, f"{years[i]}.{j + 1}")[0]
                rstar = pool[int(math.floor(u * len(pool)))]
                pseudo_inc[i, j] = m[i, j] + rstar * math.sqrt(abs(m[i, j]))
            elif fitted["has_resid"][i, j]:
                pseudo_inc[i, j] = m[i, j]          # an empty pool: no residual to add
    pseudo = np.where(fitted["known"], np.cumsum(pseudo_inc, axis=1), np.nan)
    return pseudo, chain_ladder(pseudo)


def draw(c: np.ndarray, years: list[int], fitted: dict, tid: str, rep: int, d: int,
         seed=SEED, process=True) -> dict:
    """One bootstrap draw: pseudo-data, refitted factors, projection from the pseudo
    diagonal, and the aggregated gamma pair for process variance."""
    n_ay, lags = c.shape
    pseudo, f = pseudo_refit(c, years, fitted, tid, rep, d, seed)
    if f is None:
        return {"degenerate": True}
    pos = neg = 0.0
    for i in range(n_ay):
        level = pseudo[i, fitted["last"][i]]
        for j in range(fitted["last"][i], lags - 1):
            nxt = level * f[j]
            inc = nxt - level
            if inc > 0:
                pos += inc
            else:
                neg -= inc
            level = nxt
    out = {"degenerate": False, "mean_reserve": pos - neg, "pos": pos, "neg": neg}
    if process:
        phi = fitted["phi"]
        if phi > 0:
            gp = gamma_unit(pos / phi, seed, "gamma_pos", tid, rep, d)
            gn = gamma_unit(neg / phi, seed, "gamma_neg", tid, rep, d)
            out["reserve"] = None if gp is None or gn is None else phi * (gp - gn)
        else:
            out["reserve"] = pos - neg
    return out


def odp_analytic(c: np.ndarray) -> dict:
    """Analytic ODP (quasi-Poisson GLM, log link, accident-year and lag factors)
    reserve and prediction error, England & Verrall (1999)."""
    n_ay, lags = c.shape
    inc = np.diff(np.nan_to_num(c, nan=0.0), prepend=0.0, axis=1)
    known = ~np.isnan(c)

    def design(i, j):
        x = np.zeros(1 + (n_ay - 1) + (lags - 1))
        x[0] = 1
        if i:
            x[i] = 1
        if j:
            x[n_ay - 1 + j] = 1
        return x

    obs = [(i, j) for i in range(n_ay) for j in range(lags) if known[i, j]]
    fut = [(i, j) for i in range(n_ay) for j in range(lags) if not known[i, j]]
    X = np.array([design(i, j) for i, j in obs])
    y = np.array([inc[i, j] for i, j in obs])
    beta = np.zeros(X.shape[1])
    beta[0] = math.log(y.mean())
    for _ in range(100):
        mu = np.exp(X @ beta)
        step = np.linalg.solve(X.T @ (mu[:, None] * X), X.T @ (y - mu))
        beta += step
        if np.max(np.abs(step)) < 1e-12:
            break
    mu = np.exp(X @ beta)
    phi = float(((y - mu) ** 2 / mu).sum() / (len(y) - X.shape[1]))
    cov = phi * np.linalg.inv(X.T @ (mu[:, None] * X))
    Xf = np.array([design(i, j) for i, j in fut])
    mf = np.exp(Xf @ beta)
    reserve = float(mf.sum())
    g = Xf.T @ mf
    parameter_variance = float(g @ cov @ g)
    pe = math.sqrt(phi * reserve + parameter_variance)
    return {"reserve": reserve, "prediction_error": pe, "phi": phi,
            "parameter_error": math.sqrt(parameter_variance)}


# --- M3b: Bornhuetter-Ferguson and Cape Cod on the same draws -----------------------
# Written from preregistration/m3b-implementation-notes.md. Unlike the SQL, which sums
# the positive and negative steps of the share paid once per accident year, this works
# step by step.

def box_muller(seed, stream: str, tid: str, rep: int, d: int) -> float:
    u0, u1, _ = uniforms(seed, stream, tid, rep, d, 0)
    return math.sqrt(-2 * math.log(u0)) * math.cos(2 * math.pi * u1)


def is_usable(f: np.ndarray | None) -> bool:
    """Not degenerate, and every refitted factor > 0."""
    return f is not None and bool(np.all(f > 0))


def _process(pos: float, neg: float, phi: float, family: str, seed, tid, rep, d):
    if phi <= 0:
        return pos - neg
    gp = gamma_unit(pos / phi, seed, f"{family}_pos", tid, rep, d)
    gn = gamma_unit(neg / phi, seed, f"{family}_neg", tid, rep, d)
    return None if gp is None or gn is None else phi * (gp - gn)


def method_draws(pseudo: np.ndarray, f: np.ndarray, fitted: dict, years: list[int],
                 premium: list[float], prior: dict, tid: str, rep: int, d: int,
                 decay: float, seed=SEED) -> dict:
    """BF, Cape Cod and their sensitivities for one usable draw. prior holds the book's
    elr0 (per accident year), elr0_single, sigma and sigma_mature. Returns, per method,
    the mean reserve, the summed |increments| and the reserve with process variance."""
    n_ay, lags = pseudo.shape
    last = fitted["last"]
    share = [1.0 / float(np.prod(f[j:])) for j in range(lags - 1)] + [1.0]
    diag = [pseudo[i, last[i]] for i in range(n_ay)]
    z = box_muller(seed, "bf_prior", tid, rep, d)

    def cape_cod(dk):
        return [sum(dk ** abs(i - j) * diag[j] for j in range(n_ay))
                / sum(dk ** abs(i - j) * premium[j] * share[last[j]] for j in range(n_ay))
                for i in range(n_ay)]

    ultimates = {
        "bf": [premium[i] * prior["elr0"][i] * math.exp(prior["sigma"] * z) for i in range(n_ay)],
        "cc": [premium[i] * e for i, e in enumerate(cape_cod(decay))],
    }
    if rep == 1:
        ultimates["bf_single_lr"] = [premium[i] * prior["elr0_single"] * math.exp(prior["sigma"] * z)
                                     for i in range(n_ay)]
        ultimates["bf_mature_sigma"] = [premium[i] * prior["elr0"][i] * math.exp(prior["sigma_mature"] * z)
                                        for i in range(n_ay)]
        ultimates["cc_decay_1"] = [premium[i] * e for i, e in enumerate(cape_cod(1.0))]
    out = {}
    for method, u in ultimates.items():
        pos = neg = 0.0
        for i in range(n_ay):
            for j in range(last[i], lags - 1):
                inc = u[i] * (share[j + 1] - share[j])
                if inc > 0:
                    pos += inc
                else:
                    neg -= inc
        family = "bf" if method.startswith("bf") else "cc"
        out[method] = {"mean_reserve": pos - neg, "scale": pos + neg,
                       "reserve": _process(pos, neg, fitted["phi"], family, seed, tid, rep, d)}
    return out
