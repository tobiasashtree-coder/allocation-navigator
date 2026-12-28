"""Diagnose der Empfehlung: Historie, Black-Litterman und Resampling (Spezifikation 7.2, 7.5).

Seit dem 28.12.2026 bestimmen diese Verfahren **nicht** mehr die Gewichte (E-90); das macht die
additive Kette in ``allocation/chain.py``. Hier wird nur noch geprüft:

- Passt die ökonomische Annahme je Regime zur Historie (4.4)?
- Käme ein klassischer Optimierer mit denselben Sichten zu einem ähnlichen Ergebnis, und wie
  breit streut er bei unsicheren Renditen (Schätzrisiko, Michaud-Resampling)?

Alle Renditen sind Überrenditen gegenüber Cash in Basiswährung, annualisiert.
"""

from __future__ import annotations

from dataclasses import dataclass

import cvxpy as cp
import numpy as np
import pandas as pd

from navigator.allocation.base import BaseAllocation
from navigator.allocation.chain import caps_array
from navigator.config import QUADRANTS, AppConfig


# --------------------------------------------------------------------- Regime-Renditen
def assumption_returns(config: AppConfig, assets: list[str]) -> pd.DataFrame:
    """Ökonomische Annahme (4.4): Erwartungsvektor × ``assumption_scale`` (Klassen × Quadranten)."""
    scale = float(config.base.black_litterman.get("assumption_scale", 0.025))
    exp = config.regime_map.expectations
    rows = {a: {q: float(exp.get(a, {}).get(q, 0)) * scale for q in QUADRANTS} for a in assets}
    return pd.DataFrame.from_dict(rows, orient="index")[list(QUADRANTS)]


def historical_regime_returns(
    excess: pd.DataFrame, regimes: pd.Series
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Mittlere Überrendite je Klasse im Monat nach einem Regime (annualisiert) und Anzahl.

    Das Regime zum Monatsende m wird mit der Rendite des Folgemonats verknüpft; so geht
    nur ein Regime ein, das beim Kauf bekannt war.
    """
    following = excess.shift(-1)
    aligned = regimes.reindex(excess.index)
    means, counts = {}, {}
    for q in QUADRANTS:
        mask = aligned == q
        sub = following[mask.to_numpy()]
        means[q] = sub.mean() * 12.0
        counts[q] = sub.notna().sum()
    return pd.DataFrame(means)[list(QUADRANTS)], pd.DataFrame(counts)[list(QUADRANTS)]


def james_stein(
    historical: pd.DataFrame, counts: pd.DataFrame, target: pd.DataFrame, monthly_var: pd.Series
) -> tuple[pd.DataFrame, pd.Series]:
    """James-Stein: historische Regime-Mittel je Quadrant zur ökonomischen Annahme schrumpfen.

    Schrumpfungsfaktor c = min(1, (k − 2) · mittlere Schätzvarianz / ‖Mittel − Ziel‖²) je
    Quadrant über die k Klassen (Begleitbuch Kapitel 4). Ohne Historie gilt die Annahme.
    """
    out = target.copy()
    factors = {}
    for q in QUADRANTS:
        n = counts[q].reindex(target.index).fillna(0.0)
        hist = historical[q].reindex(target.index)
        valid = (n >= 12) & hist.notna()
        k = int(valid.sum())
        if k < 3:
            factors[q] = 1.0
            continue
        est_var = (monthly_var.reindex(target.index)[valid] * 144.0 / n[valid]).mean()
        diff = hist[valid] - target.loc[valid, q]
        norm = float((diff**2).sum())
        c = 1.0 if norm == 0 else min(1.0, (k - 2) * float(est_var) / norm)
        factors[q] = c
        out.loc[valid, q] = target.loc[valid, q] + (1 - c) * diff
    return out, pd.Series(factors)


# --------------------------------------------------------------------- Black-Litterman
@dataclass
class BlackLitterman:
    """Prior, Sichten und Posterior."""

    prior: pd.Series
    posterior: pd.Series
    posterior_cov: pd.DataFrame
    views: dict[str, pd.Series]
    delta: float


def implied_returns(base: BaseAllocation, config: AppConfig) -> tuple[pd.Series, float]:
    """Reverse Optimization: π = δ Σ w; δ so, dass die Basis Sharpe ``prior_sharpe`` hat."""
    sharpe = float(config.base.black_litterman.get("prior_sharpe", 0.3))
    vol = base.volatility()
    delta = sharpe / vol if vol > 0 else 1.0
    w = base.weights.reindex(base.cov.index).fillna(0.0)
    return pd.Series(delta * (base.cov.to_numpy() @ w.to_numpy()), index=base.cov.index), delta


def black_litterman(
    base: BaseAllocation,
    config: AppConfig,
    regime_view: pd.Series | None,
    conviction: float,
    overlay_weights: pd.Series | None,
) -> BlackLitterman:
    """Posterior aus Prior und Sichten (je Klasse eine absolute Sicht, P = Einheitsmatrix).

    Ω der Regime-Sicht = τ · diag(Σ) / Überzeugung (5.4): stimmen A und B überein, wirkt die
    Sicht stärker. Die Overlay-Sicht sind die impliziten Renditen der Overlay-Gewichte für die
    vom Overlay veränderten Klassen, mit Ω = τ · diag(Σ).
    """
    tau = float(config.base.black_litterman.get("tau", 0.05))
    prior, delta = implied_returns(base, config)
    sigma = base.cov.to_numpy()
    assets = list(base.cov.index)
    rows_p, rows_q, rows_o = [], [], []
    views: dict[str, pd.Series] = {}
    floor = float(config.base.black_litterman.get("min_conviction", 0.05))
    if regime_view is not None:
        q = regime_view.reindex(assets)
        mask = q.notna().to_numpy()
        eye = np.eye(len(assets))[mask]
        rows_p.append(eye)
        rows_q.append(q.to_numpy()[mask])
        rows_o.append(tau * np.diag(sigma)[mask] / max(conviction, floor))
        views["regime"] = q
    if overlay_weights is not None:
        w_ov = overlay_weights.reindex(assets).fillna(0.0)
        w_base = base.weights.reindex(assets).fillna(0.0)
        changed = (w_ov - w_base).abs().to_numpy() > 1e-6
        if changed.any():
            implied = delta * (sigma @ w_ov.to_numpy())
            rows_p.append(np.eye(len(assets))[changed])
            rows_q.append(implied[changed])
            rows_o.append(tau * np.diag(sigma)[changed])
            views["overlay"] = pd.Series(np.where(changed, implied, np.nan), index=assets)
    if not rows_p:
        return BlackLitterman(prior, prior.copy(), base.cov + tau * base.cov, views, delta)
    p = np.vstack(rows_p)
    qv = np.concatenate(rows_q)
    omega_inv = np.diag(1.0 / np.concatenate(rows_o))
    ts_inv = np.linalg.inv(tau * sigma)
    m = np.linalg.inv(ts_inv + p.T @ omega_inv @ p)
    mu = m @ (ts_inv @ prior.to_numpy() + p.T @ omega_inv @ qv)
    post_cov = sigma + m
    return BlackLitterman(
        prior,
        pd.Series(mu, index=assets),
        pd.DataFrame(post_cov, index=assets, columns=assets),
        views,
        delta,
    )


# --------------------------------------------------------------------- Optimierer als Vergleich
@dataclass
class OptimizerCheck:
    """Gewichte eines Black-Litterman-Optimierers mit Bandbreite aus dem Resampling."""

    weights: pd.Series
    low: pd.Series
    high: pd.Series
    simulations: int


def optimizer_check(
    bl: BlackLitterman,
    base: BaseAllocation,
    config: AppConfig,
    simulations: int,
    seed: int = 20261118,
) -> OptimizerCheck | None:
    """Maximiere μ'w − ½δ w'Σw (nur long, Obergrenzen, Tracking Error ≤ Grenze).

    Mit μ = π (keine Sicht) ist die Basis das Optimum; Abweichungen kommen also nur aus den
    Sichten. Das Resampling zieht μ aus N(μ, Σ/5), dem Schätzfehler eines Mittels über 60
    Monate, und zeigt das 5-%- und 95-%-Quantil der Lösungen.
    """
    assets = list(base.cov.index)
    n = len(assets)
    sigma = base.cov.to_numpy()
    b = base.weights.reindex(assets).fillna(0.0).to_numpy()
    te = float(config.base.outputs["target_weights"].get("tracking_error_max", 0.03))
    chol = np.linalg.cholesky(sigma + 1e-10 * np.eye(n))
    w, mu = cp.Variable(n), cp.Parameter(n)
    problem = cp.Problem(
        cp.Maximize(mu @ w - 0.5 * bl.delta * cp.sum_squares(chol.T @ w)),
        [
            cp.sum(w) == 1,
            w >= 0,
            w <= caps_array(config, assets),
            cp.norm(chol.T @ (w - b), 2) <= te,
        ],
    )

    def solve(values: np.ndarray) -> np.ndarray | None:
        mu.value = values
        try:
            problem.solve(solver=cp.CLARABEL)
        except cp.SolverError:
            return None
        if problem.status not in ("optimal", "optimal_inaccurate") or w.value is None:
            return None
        return np.clip(np.asarray(w.value, dtype=float), 0.0, None)

    center = bl.posterior.reindex(assets).to_numpy()
    main = solve(center)
    if main is None:
        return None
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal((simulations, n)) @ chol.T * np.sqrt(12.0 / 60.0)
    found = [x for x in (solve(center + e) for e in noise) if x is not None]
    stack = np.array(found) if found else main[None, :]
    return OptimizerCheck(
        pd.Series(main, index=assets),
        pd.Series(np.percentile(stack, 5, axis=0), index=assets),
        pd.Series(np.percentile(stack, 95, axis=0), index=assets),
        len(found),
    )
