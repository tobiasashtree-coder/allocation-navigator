"""Basisallokation (Spezifikation 7.1): Risikoparität über vier Umfeldkörbe.

- Kovarianz: die letzten ``window_months`` Monatsrenditen in Basiswährung, exponentiell
  gewichtet (Halbwertszeit ``halflife_months``), Ledoit-Wolf-Schrumpfung zur skalierten
  Einheitsmatrix (Ledoit und Wolf 2004, wie im Begleitbuch Kapitel 4).
- Innerhalb jedes Korbs gleicher Risikobeitrag (ERC); die vier Korbportfolios tragen
  untereinander ebenfalls gleich viel Risiko (ERC auf der Kovarianz der Korbportfolios).
- Klassen in mehreren Körben erhalten die Summe ihrer Anteile; Obergrenzen (Bitcoin 3 %)
  werden eingehalten, der Überschuss geht anteilig an die übrigen Klassen.
- Cash nimmt nicht teil (E-70): bei fast null Volatilität bekäme es sonst fast das ganze
  Gewicht. Cash ist der Rest für Absicherung und Umschichtung, in der Basis 0.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from navigator.allocation.overlay import enforce_caps
from navigator.allocation.quotas import apply_quotas
from navigator.config import AppConfig

EXCLUDED = ("cash",)


def ledoit_wolf(x: np.ndarray, weights: np.ndarray) -> tuple[np.ndarray, float]:
    """Gewichtete Ledoit-Wolf-Schätzung (Ziel: mittlere Varianz mal Einheitsmatrix).

    ``x`` sind Renditen (T × N), ``weights`` Beobachtungsgewichte (Summe 1). Liefert die
    geschrumpfte Kovarianz und die Schrumpfungsintensität δ in [0, 1].
    """
    w = weights / weights.sum()
    mean = w @ x
    xc = x - mean
    sample = (xc * w[:, None]).T @ xc
    n = x.shape[1]
    mu = np.trace(sample) / n
    target = mu * np.eye(n)
    d2 = float(np.sum((sample - target) ** 2))
    # effektive Zahl der Beobachtungen bei ungleichen Gewichten
    t_eff = 1.0 / float(np.sum(w**2))
    b2_raw = 0.0
    for t in range(x.shape[0]):
        outer = np.outer(xc[t], xc[t])
        b2_raw += w[t] * float(np.sum((outer - sample) ** 2))
    b2 = min(d2, b2_raw / t_eff)
    delta = 0.0 if d2 == 0 else b2 / d2
    return delta * target + (1 - delta) * sample, delta


def covariance(returns: pd.DataFrame, config: AppConfig) -> tuple[pd.DataFrame, float]:
    """Annualisierte, geschrumpfte Kovarianz aus den letzten Monaten (nur vollständige Zeilen)."""
    cov = config.base.covariance
    window = int(cov.get("window_months", 60))
    halflife = float(cov.get("halflife_months", 30))
    recent = returns.iloc[-window:]
    # Nur Klassen mit lückenlosem Fenster (im Backtest fehlen frühe Klassen, z. B. Bitcoin).
    recent = recent.loc[:, recent.notna().all()].dropna()
    if len(recent) < 24 or recent.shape[1] < 2:
        raise ValueError(f"zu wenige vollständige Monate für die Kovarianz ({len(recent)})")
    age = np.arange(len(recent))[::-1]
    weights = 0.5 ** (age / halflife)
    values = recent.to_numpy(dtype=float)
    if cov.get("shrinkage") == "ledoit_wolf_correlation":  # nur Vergleich im Backtest (E-174)
        w = weights / weights.sum()
        size = np.sqrt(np.maximum(w @ (values - w @ values) ** 2, 1e-12))
        matrix, delta = ledoit_wolf(values / size, weights)
        matrix = matrix / np.sqrt(np.outer(np.diag(matrix), np.diag(matrix))) * np.outer(size, size)
        frame = pd.DataFrame(matrix * 12.0, index=recent.columns, columns=recent.columns)
        return frame, 0.0  # Varianzen bleiben, wie beobachtet
    matrix, delta = ledoit_wolf(values, weights)
    frame = pd.DataFrame(matrix * 12.0, index=recent.columns, columns=recent.columns)
    return frame, delta


def observed_volatility(cov: pd.DataFrame, delta: float) -> pd.Series:
    """Beobachtete Schwankung je Klasse: macht die Schrumpfung der Varianzen rückgängig.

    Die Schrumpfung hebt sehr ruhige Klassen an und senkt sehr unruhige; für Texte zählt, was der
    Anleger tatsächlich gesehen hat.
    """
    var = np.diag(cov.to_numpy())
    raw = var if delta >= 1 else (var - delta * var.mean()) / (1 - delta)
    return pd.Series(np.sqrt(np.maximum(raw, 0.0)), index=cov.index)


def erc_weights(cov: np.ndarray, budget: np.ndarray | None = None) -> np.ndarray:
    """Gewichte mit gleichem Risikobeitrag oder nach ``budget`` (long only, Summe 1)."""
    n = cov.shape[0]
    share = np.full(n, 1.0 / n) if budget is None else budget / budget.sum()
    if n == 1:
        return np.ones(1)

    def objective(y: np.ndarray) -> float:
        # Spinu (2013): min ½ y'Σy − Σ log y / n, danach normieren
        return float(0.5 * y @ cov @ y - share @ np.log(y))

    def gradient(y: np.ndarray) -> np.ndarray:
        return np.asarray(cov @ y - share / y)

    start = 1.0 / np.sqrt(np.diag(cov))
    start = start / np.sqrt(start @ cov @ start)
    result = minimize(
        objective,
        start,
        jac=gradient,
        bounds=[(1e-10, None)] * n,
        method="L-BFGS-B",
        options={"ftol": 1e-15, "gtol": 1e-12, "maxiter": 5000},
    )
    y = result.x
    # Newton-Schritte bis zur Rechengenauigkeit: Sonst entscheidet das Abbruchkriterium des Lösers,
    # ob eine Position gerade noch über einer Schwelle liegt.
    for _ in range(50):
        gap = cov @ y - share / y
        step = np.linalg.solve(cov + np.diag(share / y**2), gap)
        size = min(1.0, 0.5 / max(1e-300, float(np.max(step / y))))  # y bleibt positiv
        y = y - size * step
        if np.max(np.abs(step / y)) < 1e-13:
            break
    return np.asarray(y / y.sum())


def risk_contributions(weights: pd.Series, cov: pd.DataFrame) -> pd.Series:
    """Anteil jeder Klasse am Portfoliorisiko (Summe 1)."""
    w = weights.reindex(cov.index).fillna(0.0).to_numpy()
    sigma = cov.to_numpy()
    total = float(w @ sigma @ w)
    return pd.Series(w * (sigma @ w) / total, index=cov.index)


@dataclass
class BaseAllocation:
    """Risikoparitäts-Basis zum Stichtag."""

    weights: pd.Series
    cov: pd.DataFrame
    shrinkage: float
    basket_weights: pd.Series
    basket_members: dict[str, pd.Series]
    vols: pd.Series | None = None  # beobachtete Schwankung je Klasse, ohne Schrumpfung
    stages: pd.DataFrame | None = None  # Risikoparität, Profil und Umsetzung je Klasse

    def volatility(self) -> float:
        """Annualisierte Volatilität der Basis."""
        w = self.weights.reindex(self.cov.index).fillna(0.0).to_numpy()
        return float(np.sqrt(w @ self.cov.to_numpy() @ w))


def base_allocation(returns: pd.DataFrame, config: AppConfig) -> BaseAllocation:
    """Risikoparität über die Umfeldkörbe aus ``base.yaml``."""
    assets = [a for a in returns.columns if a not in EXCLUDED]
    cov, delta = covariance(returns[assets], config)
    members: dict[str, pd.Series] = {}
    for name, items in config.base.baskets.items():
        names = [a for a in items if a in cov.index]
        if not names:
            continue
        sub = cov.loc[names, names].to_numpy()
        budget = None
        if config.base.split_doubles:  # nur Vergleich im Backtest (E-202)
            baskets = config.base.baskets.values()
            budget = np.array([1.0 / sum(a in other for other in baskets) for a in names])
        members[name] = pd.Series(erc_weights(sub, budget), index=names)
    basket_names = list(members)
    loadings = np.zeros((len(basket_names), len(cov)))
    for i, name in enumerate(basket_names):
        loadings[i] = members[name].reindex(cov.index).fillna(0.0).to_numpy()
    basket_cov = loadings @ cov.to_numpy() @ loadings.T
    basket_w = erc_weights(basket_cov)
    weights = pd.Series(basket_w @ loadings, index=cov.index)
    weights = enforce_caps(weights[weights > 0] / weights.sum(), config)
    return BaseAllocation(
        weights=weights.reindex(cov.index).fillna(0.0),
        cov=cov,
        shrinkage=delta,
        basket_weights=pd.Series(basket_w, index=basket_names),
        basket_members=members,
        vols=observed_volatility(cov, delta),
    )


def equal_weight_base(returns: pd.DataFrame, config: AppConfig) -> BaseAllocation:
    """Alternative Basis für Szenarien: Gleichgewichtung aller verfügbaren Klassen (ohne Cash),
    Obergrenzen eingehalten; Kovarianz wie bei der Risikoparität."""
    assets = [a for a in returns.columns if a not in EXCLUDED]
    cov, delta = covariance(returns[assets], config)
    weights = enforce_caps(pd.Series(1.0 / len(cov), index=cov.index), config)
    return BaseAllocation(weights, cov, delta, pd.Series(dtype="float64"), {})


def usable(returns: pd.DataFrame, config: AppConfig) -> pd.DataFrame:
    """Renditen ohne die Klassen, die der Anleger ausgeschlossen hat."""
    return returns.drop(columns=[a for a in config.base.exclude if a in returns.columns])


def market_mix(returns: pd.DataFrame, config: AppConfig) -> dict[str, float]:
    """Marktgewichte der Aktienregionen, wie sie am Ende von ``returns`` galten (E-159).

    Ausgangspunkt ist das letzte Stützjahr, das dann schon abgeschlossen war; seither laufen die
    Gewichte mit den bekannten Renditen mit. Spätere Stützjahre und Renditen gehen nie ein. Vor dem
    ersten Stützjahr gilt dieses.
    """
    history = config.base.equity_mix_history
    if not history or returns.empty:
        return config.base.equity_mix
    now = pd.Timestamp(returns.index[-1])
    done = [y for y in history if pd.Timestamp(y, 12, 31) <= now]
    year = max(done) if done else min(history)
    mix = pd.Series(history[year], dtype="float64")
    since = returns[returns.index > pd.Timestamp(year, 12, 31)]
    known = [a for a in mix.index if a in since.columns]
    mix[known] *= (1.0 + since[known].fillna(0.0)).prod()
    return {str(k): float(v) for k, v in (mix / mix.sum()).items()}


def split_equity(
    weights: pd.Series, config: AppConfig, shares: dict[str, float] | None = None
) -> pd.Series:
    """Verteilt den Aktienanteil nach Marktgröße, wenn so eingestellt (E-126)."""
    if config.base.equity_split == "risiko":
        return weights
    mix = pd.Series(shares or config.base.equity_mix, dtype="float64")
    mix = mix[mix.index.isin(weights.index)]
    if mix.sum() <= 0:
        return weights
    out = weights.copy()
    out[mix.index] = float(weights[mix.index].sum()) * mix / mix.sum()
    return out


WORLD = "equity_world"
WORLD_NAME = "Aktien weltweit (ein Fonds)"


def world_members(config: AppConfig) -> list[str]:
    """Aktienregionen, die ein Weltfonds abdeckt; leer, wenn nicht so umgesetzt wird (E-142).

    Ist eine Region ausgeschlossen, passt kein Weltfonds; dann bleiben die Regionen einzeln.
    """
    regions = list(config.base.equity_mix)
    if config.base.equity_split != "kompakt" or set(regions) & set(config.base.exclude):
        return []
    return regions


def bundle_world(weights: pd.Series, config: AppConfig) -> pd.Series:
    """Fasst die Aktienregionen zu einer Position zusammen, wenn ein Weltfonds sie abdeckt."""
    members = [a for a in world_members(config) if a in weights.index]
    if not members:
        return weights
    out = weights.drop(members)
    out[WORLD] = float(weights[members].fillna(0.0).sum())
    return out


def unbundle_world(weights: pd.Series, config: AppConfig) -> pd.Series:
    """Verteilt die Position „Aktien weltweit“ nach Marktgröße auf die Regionen."""
    if WORLD not in weights.index:
        return weights
    mix = pd.Series(config.base.equity_mix, dtype="float64")
    share = float(weights[WORLD]) * mix / mix.sum()
    return weights.drop(WORLD).add(share, fill_value=0.0)


def position_count(weights: pd.Series, config: AppConfig) -> int:
    """Zahl der Positionen, die man tatsächlich hält."""
    return int((bundle_world(weights.fillna(0.0), config) > 5e-5).sum())


def merge_compact(base: BaseAllocation, config: AppConfig) -> BaseAllocation:
    """Ein Fonds je Untergruppe nach fester Zuordnung (E-147).

    Weil die Zuordnung nicht vom Gewicht abhängt, ändern sich die Zielgewichte so stetig wie in der
    vollständigen Umsetzung; eine Schwelle würde an ihr hin- und herspringen.
    """
    weights = base.weights[base.weights > 0].copy()
    for group in config.base.compact_groups:
        members = [a for a in group if a in weights.index]
        if len(members) > 1:
            weights[members[0]] = float(weights[members].sum())
            weights = weights.drop(members[1:])
    return replace(base, weights=weights, cov=base.cov.loc[weights.index, weights.index])


def merge_small(base: BaseAllocation, config: AppConfig) -> BaseAllocation:
    """Legt kleine Positionen innerhalb ihrer Gruppe zusammen, wenn so eingestellt (E-130).

    Die Anteile von Aktien, Anleihen, Sachwerten und Diversifikatoren bleiben gleich; die letzte
    Position einer Gruppe bleibt immer erhalten.
    """
    if config.base.equity_split == "kompakt":
        return merge_compact(base, config)
    if config.base.equity_split != "einfach":
        return base
    limit = config.base.smallest_position
    groups = {k: a.group for k, a in config.universe.assets.items()}
    weights = base.weights[base.weights > 0].copy()
    while True:
        small = weights[weights < limit].sort_values()
        found = None
        for name in small.index:
            rest = [a for a in weights.index if groups[a] == groups[name] and a != name]
            if rest and name != "cash":
                found = (name, rest)
                break
        if found is None:
            break
        name, rest = found
        share = weights[rest] / weights[rest].sum()
        weights[rest] += float(weights[name]) * share
        weights = weights.drop(name)
    return replace(base, weights=weights, cov=base.cov.loc[weights.index, weights.index])


def with_quotas(base: BaseAllocation, config: AppConfig) -> BaseAllocation:
    """Hält Mindest- und Höchstquoten ein (E-160); ein nötiger Geldmarktanteil kommt hinzu."""
    weights = apply_quotas(base.weights, config)
    if weights is base.weights:
        return base
    cov = base.cov.reindex(index=weights.index, columns=weights.index, fill_value=0.0)
    return replace(base, weights=weights, cov=cov)


def with_profile(
    core: BaseAllocation, config: AppConfig, shares: dict[str, float] | None = None
) -> BaseAllocation:
    """Mischt die Basis nach dem Anlegerprofil mit weltweiten Aktien oder Geldmarkt (E-116).

    Der Geldmarkt geht ohne Risiko in die Kovarianz ein. Fehlen Aktienklassen (Historie,
    Ausschluss), übernehmen die übrigen ihren Anteil; fehlen alle, übernimmt die Basis.
    ``shares`` sind im Backtest die damaligen Marktgewichte (``market_mix``), sonst gelten heutige.
    """
    profile = config.base.chosen_profile
    weights, cov = split_equity(core.weights, config, shares).copy(), core.cov
    mix = pd.Series(shares or config.base.equity_mix, dtype="float64")
    mix = mix[mix.index.isin(cov.index)]
    equity = profile.equity if mix.sum() > 0 else 0.0
    weights = weights * (1.0 - equity - profile.cash)
    if equity > 0:
        weights = weights.add(equity * mix / mix.sum(), fill_value=0.0).reindex(cov.index)
    if profile.cash > 0:
        weights["cash"] = profile.cash
        cov = cov.reindex(index=weights.index, columns=weights.index, fill_value=0.0)
    mixed = replace(core, weights=weights, cov=cov)
    merged = merge_small(mixed, config)
    out = with_quotas(merged, config)
    if out is mixed:
        out = replace(mixed)
    out.stages = pd.DataFrame(
        {
            "Risikoparität": core.weights,
            "Profil": weights,
            "Umsetzung": merged.weights,
            "Quoten": out.weights,
        }
    ).fillna(0.0)
    return out


def without_cash(base: BaseAllocation) -> BaseAllocation:
    """Risikoanlagen allein, auf 100 % gebracht (für Gegenproben mit einem Optimierer)."""
    if "cash" not in base.cov.index:
        return base
    weights = base.weights.drop("cash")
    return BaseAllocation(
        weights / weights.sum(),
        base.cov.drop(index="cash", columns="cash"),
        base.shrinkage,
        base.basket_weights,
        base.basket_members,
    )


def profile_base(
    returns: pd.DataFrame, config: AppConfig, method: str = "risk_parity"
) -> BaseAllocation:
    """Basis samt Ausschlüssen und Anlegerprofil: Ausgangspunkt jeder Empfehlung."""
    return with_profile(BASE_METHODS[method](usable(returns, config), config), config)


BASE_METHODS = {"risk_parity": base_allocation, "equal_weight": equal_weight_base}
