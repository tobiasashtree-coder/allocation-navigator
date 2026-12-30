"""Geplante Ein- und Auszahlungen: was kaufen oder verkaufen (E-185).

Eine Auszahlung (zum Beispiel die Ausschüttung einer Stiftung) wird aus dem finanziert, was nach
der Auszahlung über dem Ziel läge; eine Einzahlung fließt in das, was darunter läge. Dadurch nähert
sich jede Position ihrem Ziel oder bleibt stehen. Weil nichts zusätzlich getauscht wird, zählt die
Umschlaggrenze hier nicht. Ausschlüsse und verletzte Quoten kommen zuerst, und keine Zahlung
verschlimmert eine Quote, solange sich das vermeiden lässt (E-200).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from navigator.allocation.base import WORLD, WORLD_NAME, bundle_world, unbundle_world
from navigator.allocation.holding import keep_substitutes
from navigator.allocation.portfolio import (
    Portfolio,
    example_isins,
    holdings,
    quota_breaches,
    trade_plan,
)
from navigator.allocation.quotas import group_bounds
from navigator.config import AppConfig

CENT = 0.005


@dataclass
class FlowPlan:
    """Aufträge zu einer Zahlung, auf Wunsch samt fälliger Umschichtung."""

    table: pd.DataFrame
    notes: list[str] = field(default_factory=list)
    breaches: list[str] = field(default_factory=list)  # Quoten, die danach noch verletzt sind
    sold: float = 0.0  # Anteil, den die Umschichtung verkauft (zählt auf die Quartalsgrenze)


def _as_held(
    portfolio: Portfolio, target: pd.Series, config: AppConfig
) -> tuple[pd.Series, pd.Series]:
    """Gewichte und Ziele je Position, wie sie im Depot liegen.

    Mit einem Weltfonds behalten direkte Regionenfonds ihren Zielanteil; den Rest der Aktien deckt
    der Weltfonds. Enthält er eine ausgeschlossene Region, ist sein Ziel null.
    """
    held, goal = holdings(portfolio, config).fillna(0.0), target.fillna(0.0)
    if config.base.equity_split == "kompakt":
        held = bundle_world(portfolio.weights.fillna(0.0), config)
        return held, keep_substitutes(held, bundle_world(goal, config), config)[0]
    if WORLD in held.index:
        goal = goal.copy()
        rest = 0.0
        barred = set(config.base.equity_mix) & set(config.base.exclude)
        for region in () if barred else config.base.equity_mix:
            if region in goal.index and float(held.get(region, 0.0)) <= 1e-9:
                rest += float(goal[region])
                goal[region] = 0.0
        goal[WORLD] = rest
    return held, goal


def flow_orders(
    portfolio: Portfolio, target: pd.Series, amount: float, config: AppConfig
) -> pd.DataFrame:
    """Aufträge für eine Einzahlung (``amount`` > 0) oder Auszahlung (< 0) in Basiswährung.

    Spalten: Klasse, Aktion, Betrag, Ist, Neu, Ziel (Gewichte am Vermögen vorher und nachher), ISIN.
    Die Beträge ergeben zusammen genau ``amount``.
    """
    if portfolio.total is None:
        raise ValueError("Dafür braucht das Portfolio Beträge statt Prozentwerte.")
    after = portfolio.total + amount
    if after <= CENT:
        raise ValueError("Die Auszahlung ist so groß wie das Portfolio oder größer.")
    weights, goal = _as_held(portfolio, target, config)
    index = weights.index.union(goal.index)
    held = weights.reindex(index).fillna(0.0) * portfolio.total
    goal = goal.reindex(index).fillna(0.0)
    gap = goal / goal.sum() * after - held  # positiv: danach unter dem Ziel
    room = (gap if amount > 0 else -gap).clip(lower=0.0).to_numpy(dtype=float)
    change = pd.Series(_distribute(held, room, amount, portfolio.total, config), index=index)
    return _table(change, held, goal, portfolio.total, after, config)


def _distribute(
    held: pd.Series, room: np.ndarray, amount: float, total: float, config: AppConfig
) -> np.ndarray:
    """Verteilt die Zahlung auf ``room`` (Abstand zum Ziel) in der Reihenfolge der Vorgaben.

    1. Keine schon verletzte Quote soll schlimmer werden. 2. Ausgeschlossene Klassen verkaufen.
    3. Verletzte Quoten heilen. 4. Auszahlung: freies Geld. 5. Der Rest anteilig, aber nur soweit
    keine Gruppe ihre Quote verlässt. 6. Bleibt etwas übrig, anteilig ohne diese Grenze.
    """
    after, sign = total + amount, 1.0 if amount > 0 else -1.0
    now = held.to_numpy(dtype=float)
    kinds = {k: a.group for k, a in config.universe.assets.items()} | {WORLD: "Aktien"}
    group = np.array([kinds[str(a)] for a in held.index], dtype=object)
    cash = np.array([a == "cash" for a in held.index])
    barred = set(config.base.equity_mix) & set(config.base.exclude)
    gone = {*config.base.exclude, *([WORLD] if barred else [])}
    banned = np.array([str(a) in gone for a in held.index])
    done, left = np.zeros(len(now)), abs(amount)

    def take(where: np.ndarray, wanted: float) -> None:
        nonlocal done, left
        free = np.where(where, room - done, 0.0)
        part = min(wanted, left, float(free.sum()))
        if part > 1e-9:
            done = done + free * part / free.sum()
            left -= part

    # Je Gruppe: So viel muss die Zahlung bewegen, damit die Quote danach gilt.
    needs = []
    for name, (low, high) in group_bounds(config).items():
        members, value = group == name, float(now[group == name].sum())
        if amount < 0 and (need := value - high * after) > 1e-9:
            needs.append((members, need, max(0.0, value - value / total * after)))
        elif amount > 0 and (need := low * after - value) > 1e-9:
            needs.append((members, need, max(0.0, value / total * after - value)))
    for members, need, same in needs:
        take(members & banned, min(need, same))
        take(members, min(need, same) - float(done[members & banned].sum()))
    if amount < 0:
        take(banned, float("inf"))
    missing = [(m, max(0.0, need - float(done[m].sum()))) for m, need, _ in needs]
    scale = min(1.0, left / max(1e-9, sum(x for _, x in missing)))
    for members, need in missing:
        take(members, need * scale)
    if amount < 0:
        take(cash, float("inf"))
    free = room - done
    for name, (low, high) in group_bounds(config).items():
        members = group == name
        value = float((now + sign * done)[members].sum())
        most = max(0.0, value - low * after if amount < 0 else high * after - value)
        if float(free[members].sum()) > most:
            free[members] *= most / float(free[members].sum())
    if free.sum() > 1e-9:
        part = min(1.0, left / float(free.sum()))
        done, left = done + free * part, left - float(free.sum()) * part
    take(np.ones(len(now), dtype=bool), left)
    return sign * done


def flow_plan(
    portfolio: Portfolio,
    target: pd.Series,
    amount: float,
    config: AppConfig,
    asof: pd.Timestamp | None = None,
) -> FlowPlan:
    """Aufträge für eine Zahlung; mit ``asof`` zusammen mit der fälligen Umschichtung (E-200).

    Gerechnet wird erst die Zahlung, dann die Umschichtung des Rests. Beide gehen Richtung Ziel,
    deshalb entsteht je Fonds nur ein Auftrag.
    """
    table = flow_orders(portfolio, target, amount, config)
    before, after = portfolio.total or 0.0, (portfolio.total or 0.0) + amount
    notes: list[str] = []
    sold = 0.0
    if asof is not None:
        new = table["Neu"].astype(float).clip(lower=0.0)
        rest = Portfolio(
            unbundle_world(new, config),
            after,
            trades=portfolio.trades,
            trades_broken=portfolio.trades_broken,
            world=float(new.get(WORLD, 0.0)),
        )
        plan = trade_plan(rest, target, config, asof)
        if plan.needed:
            index = table.index.union(plan.table.index)
            held = table["Ist"].reindex(index).fillna(0.0) * before
            final = plan.table["Neu"].reindex(index).fillna(0.0)
            goal = plan.table["Ziel"].reindex(index).fillna(0.0)
            table = _table(final * after - held, held, goal, before, after, config)
            notes += [n for n in plan.notes if not n.startswith("In Schritten")]
            sold = plan.turnover
    if WORLD in table.index and not sold and config.base.equity_split != "kompakt":
        notes.append(
            "Das Ziel des Weltfonds umfasst hier alle Regionen, die du nicht einzeln hältst."
        )
    if group_bounds(config):
        final = unbundle_world(table["Neu"].astype(float), config)
        breaches = quota_breaches(final, config)
        if not breaches:
            notes.append("Nach diesen Aufträgen sind alle Quoten eingehalten.")
        return FlowPlan(table, list(dict.fromkeys(notes)), breaches, sold)
    return FlowPlan(table, notes, [], sold)


def _table(
    change: pd.Series,
    held: pd.Series,
    goal: pd.Series,
    before: float,
    after: float,
    config: AppConfig,
) -> pd.DataFrame:
    """Auftragstabelle aus Änderungen und Beständen in Geld."""
    index = change.index
    names = {k: a.name for k, a in config.universe.assets.items()} | {WORLD: WORLD_NAME}
    actions = []
    for asset, value in change.items():
        up, down = ("aufstocken", "abbauen") if asset == "cash" else ("kaufen", "verkaufen")
        actions.append(up if value > CENT else down if value < -CENT else "–")
    isins = example_isins(config)
    table = pd.DataFrame(
        {
            "Klasse": [names.get(str(a), str(a)) for a in index],
            "Aktion": actions,
            "Betrag": change,
            "Ist": held / before,
            "Neu": (held + change) / after,
            "Ziel": goal,
            "ISIN": [isins.get(str(a), "–") for a in index],
        },
        index=pd.Index(index, name="asset"),
    )
    if WORLD in index and config.base.equity_split != "kompakt":
        table.loc[WORLD, "ISIN"] = "dein Weltfonds"
    # Reihenfolge der Ausführung: erst verkaufen, dann kaufen, jeweils das Größte zuerst
    order = np.lexsort((-table["Betrag"].abs().to_numpy(), table["Betrag"].to_numpy() > CENT))
    return table.iloc[order]
