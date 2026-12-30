"""Was der Anleger heute hält: Risiko des Bestands, Aufträge für einen Weltfonds (E-178/179)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from navigator.allocation.base import EXCLUDED, covariance
from navigator.backtest.metrics import drawdowns
from navigator.config import AppConfig
from navigator.formatting import pct

TOO_HIGH_RATIO = 1.25
TOO_HIGH_POINTS = 0.01
"""Deutlich riskanter: ein Viertel und mindestens ein Prozentpunkt mehr Schwankung als das Ziel."""
LOSS_POINTS = 0.03
"""Beim größten Rückgang zählt ein Viertel und mindestens drei Prozentpunkte mehr (E-214)."""
MIN_COVERAGE = 0.7
"""So viel des Vermögens braucht je Monat bekannte Renditen, damit der Rückblick zählt."""
MIN_MONTHS = 60


@dataclass(frozen=True)
class HoldingRisk:
    """Risiko von Bestand und Ziel, beide auf dieselbe Weise geschätzt."""

    held: float  # Schwankung pro Jahr
    target: float
    held_loss: float = float("nan")  # größter Rückgang im Rückblick (positiv)
    target_loss: float = float("nan")
    since: int = 0  # erstes Jahr des Rückblicks
    limit: float | None = None  # Rückgang, den der Anleger laut seinen Angaben aushält

    @property
    def beyond_limit(self) -> bool:
        """Fiel der Bestand im Rückblick tiefer als die eigene Grenze und tiefer als das Ziel?"""
        if np.isnan(self.held_loss) or self.limit is None:
            return False
        worse = round(self.held_loss * 100) > round(self.target_loss * 100)
        return worse and round(self.held_loss * 100) > round(self.limit * 100)

    @property
    def above_target(self) -> bool:
        """Schwankt oder fiel der Bestand deutlich stärker als das Ziel?"""
        swings = self.held > max(self.target * TOO_HIGH_RATIO, self.target + TOO_HIGH_POINTS)
        goal = self.target_loss
        falls = self.held_loss > max(goal * TOO_HIGH_RATIO, goal + LOSS_POINTS)
        return swings or falls

    @property
    def too_high(self) -> bool:
        """Ist der Bestand deutlich riskanter als das Ziel oder die eigene Verlustgrenze?"""
        return self.above_target or self.beyond_limit

    @property
    def headline(self) -> str:
        """Warnung in einem Satzteil ohne Punkt."""
        if self.above_target:
            return "Dein Bestand ist deutlich riskanter als dein Ziel"
        return "Dein Bestand kann tiefer fallen, als du aushalten willst"

    @property
    def text(self) -> str:
        """Bestand und Ziel in Worten."""
        out = (
            f"Geschätzte Schwankung pro Jahr: dein Bestand {pct(self.held)}, dein Ziel "
            f"{pct(self.target)}."
        )
        if not np.isnan(self.held_loss):
            out += (
                f" Größter Rückgang mit diesen Gewichten seit {self.since} (Näherung aus "
                f"Monatswerten): Bestand rund {pct(self.held_loss, 0)}, Ziel rund "
                f"{pct(self.target_loss, 0)}."
            )
        if self.beyond_limit and self.limit is not None:
            out += f" Aushalten willst du laut deinen Angaben höchstens {pct(self.limit, 0)}."
        return out


def _mix_returns(weights: pd.Series, returns: pd.DataFrame) -> pd.Series:
    """Monatsrenditen einer festen Mischung; fehlende Klassen übernehmen anteilig die übrigen."""
    held = weights[weights > 1e-9]
    r = returns.reindex(columns=held.index)
    known = r.notna().mul(held, axis=1).sum(axis=1)
    mixed = r.mul(held, axis=1).sum(axis=1, min_count=1) / known.where(known > 0)
    return mixed.where(known >= MIN_COVERAGE * float(held.sum()))


def keep_substitutes(
    held: pd.Series, target: pd.Series, config: AppConfig
) -> tuple[pd.Series, list[str]]:
    """„Kompakt“: Rechnet vorhandene verwandte Anlagen auf das Ziel ihrer Gruppe an (E-209).

    ``compact_groups`` legt fest, welche Klassen ein Fonds vertritt. Fehlt bei ihm noch etwas zum
    Gruppenziel, füllt der Bestand der anderen Klassen die Lücke, höchstens mit dem Anteil aus
    ``compact_keep`` und der Obergrenze der Klasse. Das Gruppenziel ändert sich nicht. Liefert das
    angepasste Ziel und die behaltenen Klassen.
    """
    if config.base.equity_split != "kompakt":
        return target, []
    out, kept = target.fillna(0.0).copy(), []
    caps = config.base.constraints.get("max_weight", {})
    for group in config.base.compact_groups:
        members = [a for a in group if a not in config.base.exclude]
        total = float(out.reindex(members).fillna(0.0).sum())
        if len(members) < 2 or total <= 1e-9:
            continue
        lead = next((a for a in members if float(target.get(a, 0.0)) > 1e-9), members[0])
        room = max(0.0, total - float(held.get(lead, 0.0)))
        for asset in members:
            if asset == lead:
                continue
            limit = min(config.base.compact_keep.get(asset, 0.0) * total, caps.get(asset, 1.0))
            part = min(float(held.get(asset, 0.0)), limit, room)
            out[asset] = part
            room -= part
            if part > 5e-5:
                kept.append(asset)
        out[lead] = total - float(out.reindex([a for a in members if a != lead]).sum())
    return out[out > 0], kept


def todays_loss(weights: pd.Series, returns: pd.DataFrame) -> float:
    """Größter Rückgang dieser festen Gewichte über die ganze Historie (positiv), sonst ``nan``."""
    mixed = _mix_returns(weights.fillna(0.0), returns).dropna()
    return -float(drawdowns(mixed).min()) if len(mixed) >= MIN_MONTHS else float("nan")


def holding_risk(
    held: pd.Series,
    target: pd.Series,
    returns: pd.DataFrame,
    config: AppConfig,
    limit: float | None = None,
) -> HoldingRisk | None:
    """Vergleicht Bestand und Ziel; ``returns`` nur bis zum Stichtag. ``None`` ohne Historie."""
    held = held.fillna(0.0)
    target = keep_substitutes(held, target.fillna(0.0), config)[0]
    banned = [a for a in config.base.exclude if float(held.get(a, 0.0)) <= 1e-9]
    columns = [a for a in returns.columns if a not in EXCLUDED and a not in banned]
    try:
        cov, _ = covariance(returns[columns], config)
    except ValueError:
        return None

    def volatility(weights: pd.Series) -> float:
        w = weights.reindex(cov.index).fillna(0.0).to_numpy(dtype=float)
        return float(np.sqrt(w @ cov.to_numpy() @ w))

    both = pd.DataFrame(
        {"held": _mix_returns(held, returns), "target": _mix_returns(target, returns)}
    ).dropna()
    risk = (volatility(held), volatility(target))
    if len(both) < MIN_MONTHS:
        return HoldingRisk(*risk)
    return HoldingRisk(
        *risk,
        -float(drawdowns(both["held"]).min()),
        -float(drawdowns(both["target"]).min()),
        int(both.index[0].year),
        limit,
    )


@dataclass
class WorldOrders:
    """Aufträge, wenn ein Weltfonds gehalten wird: der Fonds selbst und direkte Regionenfonds."""

    current: np.ndarray  # direkt gehaltene Anteile je Klasse
    target: np.ndarray
    delta: np.ndarray
    fund: tuple[float, float, float]  # Weltfonds: Ist, Ziel, Änderung
    cut: bool = False  # ein Teil des Tauschs zwischen Regionen folgt später


def _absorb(
    out: np.ndarray, fund: float, held: float, regions: np.ndarray, minimum: float
) -> float:
    """Kleine Aufträge je Region bleiben im Weltfonds; liefert dessen neue Änderung."""
    small = regions & (np.abs(out) < minimum - 1e-12)
    rest = float(out[small].sum())
    if held + fund + rest < 1e-9:  # der Fonds wird ganz verkauft und kann nichts auffangen
        return fund
    out[small] = 0.0
    return fund + rest


def world_orders(
    current: np.ndarray,
    target: np.ndarray,
    delta: np.ndarray,
    mix: np.ndarray,
    held: float,
    minimum: float,
    swap_left: float,
) -> WorldOrders:
    """Übersetzt Änderungen je Region in ausführbare Aufträge (E-179).

    Aus einem Weltfonds lässt sich keine einzelne Region verkaufen. Behalten wird so viel vom
    Fonds, wie in keiner Region zu viel ist; den Rest decken direkte Regionenfonds. Kleine
    Unterschiede (unter ``minimum``) bleiben im Weltfonds. ``swap_left`` begrenzt, wie viel
    zusätzlich nur zwischen den Regionen getauscht wird. Die Aktiensumme ändert sich nicht.
    """
    regions = mix > 0

    def keep(weights: np.ndarray) -> float:
        return float(max(0.0, min(held, float(np.min(weights[regions] / mix[regions])))))

    direct = np.where(regions, np.maximum(current - held * mix, 0.0), current)
    goal = keep(target)
    wanted = np.where(regions, np.maximum(target - goal * mix, 0.0), target)
    out, fund, cut = delta.copy(), 0.0, 0.0
    if (np.abs(delta[regions]) > 5e-5).any():
        new = current + delta
        kept = keep(new)
        out[regions] = (new - kept * mix - direct)[regions]
        fund = kept - held
        # Eine Region über dem Ziel nicht direkt nachkaufen, nur weil der Fonds kleiner wird
        extra = np.where(regions, np.clip(np.minimum(out, new - target), 0.0, None), 0.0)
        if extra.sum() > 0:
            extra *= min(1.0, max(0.0, -fund) / float(extra.sum()))
            out, fund = out - extra, fund + float(extra.sum())
        # Direkte Regionenfonds, die später fehlen würden, nicht verkaufen: lieber mehr vom Fonds
        needed = np.where(regions, np.clip(-out - np.maximum(direct - wanted, 0.0), 0.0, None), 0.0)
        if needed.sum() > 0:
            needed *= min(1.0, max(0.0, held + fund - goal) / float(needed.sum()))
            out, fund = out + needed, fund - float(needed.sum())
        fund = _absorb(out, fund, held, regions, minimum)
        buys = np.where(regions, np.maximum(out, 0.0), 0.0)
        net = max(0.0, float(delta[regions].sum()))
        swap = min(float(buys.sum()) - net, -fund)
        if swap > swap_left + 1e-12:  # Tausch zwischen Regionen auf mehrere Quartale verteilen
            cut = swap - max(0.0, swap_left)
            out = out - buys * cut / buys.sum()
            fund = _absorb(out, fund + cut, held, regions, minimum)
    return WorldOrders(direct, wanted, out, (held, goal, fund), cut > 0)
