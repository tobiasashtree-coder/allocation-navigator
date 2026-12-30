"""Geplante Ein- und Auszahlungen: was kaufen oder verkaufen (E-185).

Eine Auszahlung (zum Beispiel die Ausschüttung einer Stiftung) wird aus dem finanziert, was nach
der Auszahlung über dem Ziel läge; eine Einzahlung fließt in das, was darunter läge. Dadurch nähert
sich jede Position ihrem Ziel oder bleibt stehen. Weil nichts zusätzlich getauscht wird, zählt die
Umschlaggrenze hier nicht.
"""

from __future__ import annotations

import pandas as pd

from navigator.allocation.base import WORLD, WORLD_NAME, bundle_world
from navigator.allocation.portfolio import Portfolio, example_isins, holdings
from navigator.config import AppConfig

CENT = 0.005


def _as_held(
    portfolio: Portfolio, target: pd.Series, config: AppConfig
) -> tuple[pd.Series, pd.Series]:
    """Gewichte und Ziele je Position, wie sie im Depot liegen.

    Mit einem Weltfonds behalten direkte Regionenfonds ihren Zielanteil; den Rest der Aktien deckt
    der Weltfonds. Enthält er eine ausgeschlossene Region, ist sein Ziel null.
    """
    held, goal = holdings(portfolio, config).fillna(0.0), target.fillna(0.0)
    if config.base.equity_split == "kompakt":
        return bundle_world(portfolio.weights.fillna(0.0), config), bundle_world(goal, config)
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
    side = gap.clip(lower=0.0) if amount > 0 else (-gap).clip(lower=0.0)
    change, left = pd.Series(0.0, index=index), abs(amount)
    if amount < 0 and "cash" in index:  # freies Geld zuerst
        change["cash"] = min(left, float(side["cash"]))
        left -= float(change["cash"])
        side["cash"] = 0.0
    if left > 1e-9 and side.sum() > 0:
        change += side / side.sum() * left
    if amount < 0:
        change = -change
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
            "Ist": held / portfolio.total,
            "Neu": (held + change) / after,
            "Ziel": goal,
            "ISIN": [isins.get(str(a), "–") for a in index],
        },
        index=pd.Index(index, name="asset"),
    )
    if WORLD in index and config.base.equity_split != "kompakt":
        table.loc[WORLD, "ISIN"] = "dein Weltfonds"
    return table.sort_values("Betrag", key=lambda x: -x.abs(), kind="stable")
