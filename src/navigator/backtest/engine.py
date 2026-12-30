"""Backtest (Spezifikation 8): monatlicher Walk-Forward, quartalsweise Umschichtung.

Entscheidung am Quartalsende t nur mit Daten bis t; die neuen Gewichte gelten ab dem
Folgemonat (Umsetzung zum Schluss des ersten Handelstags von t+1, mit Monatsdaten als
Rendite des Folgemonats genähert). Zwischen den Umschichtungen treiben die Gewichte mit den
Renditen. Kosten: Summe |Δw| × Kostensatz je Klasse. Alle Renditen in Basiswährung.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import cvxpy as cp
import numpy as np
import pandas as pd

from navigator.allocation.base import (
    BaseAllocation,
    base_allocation,
    covariance,
    erc_weights,
    market_mix,
    usable,
    with_profile,
)
from navigator.allocation.chain import (
    caps_array,
    expectation_matrix,
    rebalance_core,
    settle_tilt,
    tilt_core,
    tilt_limits,
)
from navigator.allocation.influence import (
    Level,
    agreed_strength,
    as_vector,
    combined_strength,
    level_probabilities,
)
from navigator.allocation.overlay import apply_overlay, enforce_caps
from navigator.allocation.quotas import apply_quotas
from navigator.allocation.recommend import conviction_at, probabilities_at
from navigator.config import QUADRANTS, AppConfig

WeightFn = Callable[[pd.Timestamp], pd.Series]


@dataclass
class Inputs:
    """Alle Eingaben des Backtests (Point-in-Time je Stichtag)."""

    returns: pd.DataFrame  # Monatsrenditen in Basiswährung, inkl. cash
    probs: dict[str, pd.DataFrame]  # "a", "b": Spalten p_<Quadrant>
    conviction: pd.Series
    regimes: pd.Series  # Methode A, führender Quadrant (Placebo, Voraussicht, Bericht)
    debt_phase: pd.Series = field(default_factory=pd.Series)  # US, gemessen, je Monatsende
    debt_scores: pd.DataFrame = field(default_factory=pd.DataFrame)  # Länder je Monatsende
    scores: pd.DataFrame = field(default_factory=pd.DataFrame)  # A weltweit: growth, inflation
    dispersion: dict[str, float] = field(default_factory=dict)  # üblicher Ausschlag je Ebene
    synthetic: dict[str, int] = field(default_factory=dict)  # letztes Jahr mit berechneten Renditen
    prices: pd.Series = field(default_factory=pd.Series)  # Verbraucherpreise, nur für den Bericht


@dataclass
class StrategyResult:
    """Wertentwicklung einer Strategie."""

    name: str
    returns: pd.Series  # nach Kosten
    gross: pd.Series
    weights: pd.DataFrame  # Gewichte zu Monatsbeginn
    turnover: pd.Series
    costs: pd.Series
    implementable: bool = True
    note: str = ""


def rebalance_dates(index: pd.DatetimeIndex, start: str, frequency: str) -> list[pd.Timestamp]:
    """Entscheidungstermine: Quartalsenden (oder jedes Monatsende) ab ``start``."""
    dates = [d for d in index if d >= pd.Timestamp(start) + pd.offsets.MonthEnd(0)]
    if frequency == "quarterly":
        dates = [d for d in dates if d.month in (3, 6, 9, 12)]
    return dates


def simulate(
    name: str,
    returns: pd.DataFrame,
    decide: WeightFn,
    dates: list[pd.Timestamp],
    costs_bps: dict[str, float],
    band: float,
    implementable: bool = True,
    note: str = "",
    caps: dict[str, float] | None = None,
    turnover_max: float = 0.0,
) -> StrategyResult:
    """Läuft die Strategie über die Historie; ``decide(t)`` liefert das Ziel und sieht nur ≤ t.

    Vom Bestand zum Ziel geht es mit derselben Regel wie in der Empfehlung
    (``rebalance_core``: No-Trade-Band, Umschlaggrenze; ``turnover_max`` 0 = keine Grenze).
    """
    columns = list(returns.columns)
    matrix = returns.to_numpy(dtype=float)
    cash = matrix[:, columns.index("cash")] if "cash" in columns else np.zeros(len(returns))
    matrix = np.where(np.isnan(matrix), np.nan_to_num(cash)[:, None], matrix)
    cost_rate = np.array([costs_bps.get(c, 0.0) / 1e4 for c in columns])
    cap = np.array([(caps or {}).get(c, 1.0) for c in columns])
    is_cash = np.array([c == "cash" for c in columns])
    position = {c: i for i, c in enumerate(columns)}

    def vector(weights: pd.Series) -> np.ndarray:
        out = np.zeros(len(columns))
        out[[position[str(a)] for a in weights.index]] = weights.to_numpy(dtype=float)
        return out

    first = returns.index.get_loc(dates[0])
    assert isinstance(first, int)
    months = returns.index[first + 1 :]
    decisions = set(dates)
    n = len(months)
    gross, turn, cost = np.zeros(n), np.zeros(n), np.zeros(n)
    held = np.zeros((n, len(columns)))
    current = np.zeros(len(columns))
    pending: np.ndarray | None = vector(decide(dates[0]))
    for k, month in enumerate(months):
        if pending is not None:
            invested = current.sum() > 0
            new = (
                rebalance_core(current, pending, cap, band, turnover_max, is_cash)
                if invested
                else pending
            )
            delta = np.abs(new - current)
            turn[k], cost[k] = 0.5 * delta.sum(), float(delta @ cost_rate)
            current, pending = new, None
        held[k] = current
        r = matrix[first + 1 + k]
        gross[k] = float(current @ r)
        current = current * (1 + r)
        current = current / current.sum()
        if month in decisions:
            pending = vector(decide(month))
    return StrategyResult(
        name,
        pd.Series(gross - cost, index=months),
        pd.Series(gross, index=months),
        pd.DataFrame(held, index=months, columns=columns),
        pd.Series(turn, index=months),
        pd.Series(cost, index=months),
        implementable,
        note,
    )


# --------------------------------------------------------------------- Entscheidungsregeln
@dataclass
class _Frame:
    """Vorberechnete Größen eines Stichtags für den schnellen Regime-Tilt."""

    assets: list[str]
    base: np.ndarray
    cov: np.ndarray
    expectations: np.ndarray
    limits: np.ndarray
    caps: np.ndarray


class Decider:
    """Bausteine der Strategien je Stichtag; dieselbe Kette wie die Empfehlung."""

    def __init__(self, config: AppConfig, inputs: Inputs) -> None:
        self.config = config
        self.inputs = inputs
        out = config.base.outputs
        self.scale = float(out["tilts"].get("scale", 1.0))
        self.te_max = float(out["target_weights"].get("tracking_error_max", 0.03))
        self._base: dict[pd.Timestamp, BaseAllocation] = {}
        self._core: dict[pd.Timestamp, BaseAllocation] = {}  # vor dem Anlegerprofil
        self._frames: dict[pd.Timestamp, _Frame] = {}
        self._level_probs: dict[bool, pd.DataFrame] = {}
        # E-80: die manuelle Einschätzung stammt von 2026 und wäre früher Look-ahead
        self._measured = config.model_copy(deep=True)
        self._measured.debt_cycle.phase_source = "measured"

    def known_returns(self, t: pd.Timestamp) -> pd.DataFrame:
        return self.inputs.returns[self.inputs.returns.index <= t]

    def mix(self, t: pd.Timestamp) -> dict[str, float]:
        """Damalige Marktgewichte der Aktienregionen (E-159)."""
        return market_mix(self.known_returns(t), self.config)

    def base(self, t: pd.Timestamp) -> BaseAllocation:
        if t not in self._base:
            if t not in self._core:
                self._core[t] = base_allocation(
                    usable(self.known_returns(t), self.config), self.config
                )
            self._base[t] = with_profile(self._core[t], self.config, self.mix(t))
        return self._base[t]

    def frame(self, t: pd.Timestamp) -> _Frame:
        if t not in self._frames:
            base = self.base(t)
            assets = list(base.cov.index)
            weights = base.weights.reindex(assets).fillna(0.0).to_numpy()
            self._frames[t] = _Frame(
                assets,
                weights / weights.sum(),
                base.cov.to_numpy(),
                expectation_matrix(self.config, assets),
                tilt_limits(self.config, assets),
                caps_array(self.config, assets),
            )
        return self._frames[t]

    def probs(self, method: str, t: pd.Timestamp) -> np.ndarray | None:
        frame = self.inputs.probs.get(method)
        value = None if frame is None else probabilities_at(frame, t)
        if value is None or value.isna().any():
            return None
        return np.asarray(value.to_numpy(dtype=float) / float(value.sum()))

    def conviction(self, t: pd.Timestamp) -> float:
        return conviction_at(self.inputs.conviction, t)

    def overlay_weights(self, t: pd.Timestamp) -> np.ndarray:
        phase = self.inputs.debt_phase[self.inputs.debt_phase.index <= t].dropna()
        measured = {"US": str(phase.iloc[-1]) if not phase.empty else None}
        scores_frame = self.inputs.debt_scores[self.inputs.debt_scores.index <= t]
        scores = scores_frame.iloc[-1].to_dict() if not scores_frame.empty else {}
        result = apply_overlay(self.base(t).weights, self._measured, measured, scores)
        weights = result.weights.reindex(self.frame(t).assets).fillna(0.0).to_numpy()
        weights = weights / weights.sum()
        if self.config.base.quotas:
            held = apply_quotas(pd.Series(weights, index=self.frame(t).assets), self.config)
            weights = held.to_numpy()
        return np.asarray(weights)

    def tilted(
        self,
        t: pd.Timestamp,
        probs: np.ndarray | None,
        strength: float,
        overlay: bool = False,
        scale_factor: float = 1.0,
    ) -> pd.Series:
        """Ziel = Basis + Overlay + Regime-Tilt (``allocation/chain.py``)."""
        f = self.frame(t)
        start = self.overlay_weights(t) if overlay else f.base
        weights = start
        if probs is not None and strength > 0:
            tilt = tilt_core(
                f.expectations,
                probs,
                strength,
                self.scale * scale_factor,
                f.limits,
                start,
                f.caps,
                f.cov,
                self.te_max,
            )
            tilt = settle_tilt(tilt, start, f.cov, self.te_max, f.assets, self.config)
            weights = start + tilt.sum(axis=1)
        return pd.Series(weights, index=f.assets)

    # -- Strategien -------------------------------------------------------------------------
    def static_base(self, t: pd.Timestamp) -> pd.Series:
        return self.tilted(t, None, 0.0)

    def regime(self, method: str, with_overlay: bool) -> WeightFn:
        """``ab``: A mit Überzeugung skaliert; ``a``/``b``: eine Methode mit voller Stärke."""

        def decide(t: pd.Timestamp) -> pd.Series:
            strength = self.conviction(t) if method == "ab" else 1.0
            source = "a" if method == "ab" else method
            return self.tilted(t, self.probs(source, t), strength, with_overlay)

        return decide

    def level_signal(self, level: Level, t: pd.Timestamp) -> tuple[np.ndarray, float] | None:
        """Wahrscheinlichkeiten und Stärke der Hauptvariante auf einer Stufe (E-109)."""
        key = level.standardize
        if key not in self._level_probs:
            k = self.config.regime_map.rules.logistic_k
            self._level_probs[key] = level_probabilities(self.inputs.scores, k, key)
        a = as_vector(probabilities_at(self._level_probs[key], t))
        if a is None:
            return None
        b = self.probs("b", t)
        if b is None:
            return a, 0.0
        if level.agreement == "direction":
            f = self.frame(t)
            return a, combined_strength(f.expectations, f.limits, a, b)
        return a, agreed_strength(a, b)

    def level_strategy(self, level: Level) -> WeightFn:
        """Hauptvariante mit der Stufe ``level`` des Makro-Einflusses."""
        return self.signal_strategy(lambda t: self.level_signal(level, t), level.scale)

    def signal_strategy(
        self,
        signal: Callable[[pd.Timestamp], tuple[np.ndarray, float] | None],
        scale_factor: float = 1.0,
    ) -> WeightFn:
        """Basis plus Tilt aus einem vorgegebenen Signal (Placebo, Voraussicht)."""

        def decide(t: pd.Timestamp) -> pd.Series:
            value = signal(t)
            if value is None:
                return self.static_base(t)
            return self.tilted(t, *value, scale_factor=scale_factor)

        return decide

    def sixty_forty(self, t: pd.Timestamp) -> pd.Series:
        spec = self.config.backtest.benchmarks.get("sixty_forty", {})
        eq, bonds = spec.get("weights", [0.6, 0.4])
        world = self.mix(t)
        known = self.known_returns(t).iloc[-1]
        world = {k: v for k, v in world.items() if pd.notna(known.get(k))}
        total = sum(world.values())
        weights = {k: eq * v / total for k, v in world.items()}
        weights[str(spec.get("bonds", "bond_eur_long"))] = bonds
        return pd.Series(weights)

    def plain_parity(self, t: pd.Timestamp) -> pd.Series:
        """Risikoparität über alle Klassen ohne Umfeldkörbe: niemand ist doppelt eingeplant."""
        self.base(t)
        core = self._core[t].cov
        weights = pd.Series(erc_weights(core.to_numpy()), index=core.index)
        return enforce_caps(weights, self.config)

    def equal_weight(self, t: pd.Timestamp) -> pd.Series:
        known = self.known_returns(t).iloc[-36:]
        assets = [a for a in known.columns if a != "cash" and known[a].notna().all()]
        return enforce_caps(pd.Series(1.0 / len(assets), index=assets), self.config)

    def minimum_variance(self, t: pd.Timestamp) -> pd.Series:
        cov, _ = covariance(
            self.known_returns(t).drop(columns=["cash"], errors="ignore"), self.config
        )
        n = len(cov)
        w = cp.Variable(n)
        caps = np.array(
            [self.config.base.constraints.get("max_weight", {}).get(a, 1.0) for a in cov.index]
        )
        problem = cp.Problem(
            cp.Minimize(cp.quad_form(w, cp.psd_wrap(cov.to_numpy()))),
            [cp.sum(w) == 1, w >= 0, w <= caps],
        )
        problem.solve(solver=cp.CLARABEL)
        values = np.clip(np.asarray(w.value, dtype=float), 0, None)
        return pd.Series(values / values.sum(), index=cov.index)


def one_hot(regime: str) -> np.ndarray:
    """Wahrscheinlichkeit 1 für einen Quadranten."""
    return np.array([1.0 if q == regime else 0.0 for q in QUADRANTS])


def placebo_orders(regimes: pd.Series, n: int, seed: int) -> list[np.ndarray]:
    """Zufällige Reihenfolgen der beobachteten Regime-Episoden (gleiche Verweildauern).

    Jede Folge ist eine Umordnung der Monatspositionen: Zusammenhängende Episoden bleiben ganz,
    nur ihre Reihenfolge wechselt. Wahrscheinlichkeiten und Überzeugung wandern mit; die Größe
    der Abweichungen ist damit dieselbe wie in der echten Strategie, nur der Zeitpunkt ist
    zufällig (E-94).
    """
    values = regimes.fillna("–").astype(str).to_numpy()
    if len(values) == 0:
        return []
    cuts = np.flatnonzero(values[1:] != values[:-1]) + 1
    spells = np.split(np.arange(len(values)), cuts)
    rng = np.random.default_rng(seed)
    return [np.concatenate([spells[i] for i in rng.permutation(len(spells))]) for _ in range(n)]
