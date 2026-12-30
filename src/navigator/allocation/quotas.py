"""Mindest- und Höchstquoten je Gruppe, zum Beispiel aus einer Anlagerichtlinie (E-160).

``base.quotas`` nennt je Gruppe (Aktien, Anleihen, Sachwerte, Diversifikatoren, Liquidität) einen
kleinsten und größten Anteil; ``Fremdwährung`` begrenzt den ungesicherten Fremdwährungsanteil. Die
Gruppenquoten verändern die Basis so wenig wie möglich: Alle Gruppen werden mit demselben Faktor
skaliert und an ihren Grenzen festgehalten, die Verhältnisse innerhalb einer Gruppe bleiben. Die
Makro-Anpassung wird gekürzt, bevor sie eine Quote verletzt. Die Fremdwährungsgrenze ändert keine
Gewichte: Sie lässt sich mit abgesicherten Anteilsklassen erfüllen, deshalb nennt das Tool den
Betrag, der abzusichern ist.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from navigator.config import AppConfig

CURRENCY = "Fremdwährung"
CASH_GROUP = "Liquidität"
TOLERANCE = 0.005
"""So weit darf das gehaltene Portfolio durch Kursbewegungen neben einer Quote liegen."""


def group_names(config: AppConfig) -> list[str]:
    """Gruppen, für die Quoten möglich sind, in der Reihenfolge des Universums."""
    return list(dict.fromkeys(a.group for a in config.universe.enabled_assets().values()))


def group_bounds(config: AppConfig) -> dict[str, tuple[float, float]]:
    """Gesetzte Quoten je Gruppe als Anteile, ohne die Fremdwährung."""
    return {g: (b[0], b[1]) for g, b in config.base.quotas.items() if g != CURRENCY}


def group_capacity(config: AppConfig, members: list[str]) -> float:
    """So viel können die Klassen ``members`` zusammen tragen (Bitcoin zum Beispiel nur 3 %)."""
    caps = config.base.constraints.get("max_weight", {})
    return float(sum(float(caps.get(a, 1.0)) for a in members))


def quota_problem(config: AppConfig, quotas: dict[str, tuple[float, float]]) -> str | None:
    """Verständliche Meldung, wenn die Quoten nicht erfüllbar sind."""
    groups = group_names(config)
    left: dict[str, list[str]] = {g: [] for g in groups}
    for key, spec in config.universe.enabled_assets().items():
        if key not in config.base.exclude:
            left[spec.group].append(key)
    low_sum = high_sum = 0.0
    for name, (low, high) in quotas.items():
        if name not in groups and name != CURRENCY:
            return f"Unbekannte Gruppe in den Quoten: {name}."
        if not 0 <= low <= high <= 1:
            return f"{name}: Mindestens und höchstens müssen zwischen 0 und 100 % liegen."
        if name == CURRENCY:
            if low > 0:
                return "Bei der Fremdwährung ist nur ein Höchstwert möglich."
            continue
        if not left[name] and low > 0:
            return (
                f"{name}: Alle Anlagen dieser Gruppe sind ausgeschlossen, ein Minimum geht nicht."
            )
        if low > (room := group_capacity(config, left[name])) + 1e-9:
            names = ", ".join(config.universe.assets[a].name for a in left[name])
            return (
                f"{name}: Mindestens {low * 100:.0f} % geht nicht. Übrig ist nur {names}, erlaubt "
                f"sind dafür zusammen höchstens {room * 100:.0f} %."
            )
    for name in groups:
        low, high = quotas.get(name, (0.0, 1.0))
        low_sum += low
        high_sum += min(high, group_capacity(config, left[name]))
    if low_sum > 1 + 1e-9:
        return "Die Mindestquoten ergeben zusammen mehr als 100 %."
    if high_sum < 1 - 1e-9:
        return "Die Höchstquoten ergeben zusammen weniger als 100 %."
    return None


def group_totals(weights: pd.Series, config: AppConfig) -> pd.Series:
    """Summe der Gewichte je Gruppe."""
    groups = [config.universe.assets[str(a)].group for a in weights.index]
    return weights.fillna(0.0).groupby(groups).sum()


def _fit(totals: np.ndarray, low: np.ndarray, high: np.ndarray) -> np.ndarray:
    """Anteile mit gemeinsamem Faktor skaliert und auf [low, high] begrenzt; Summe 1."""
    small, large = 0.0, 1.0
    while np.clip(large * totals, low, high).sum() < 1.0 - 1e-12 and large < 1e9:
        large *= 2.0
    for _ in range(200):
        middle = (small + large) / 2.0
        if np.clip(middle * totals, low, high).sum() < 1.0:
            small = middle
        else:
            large = middle
    return np.asarray(np.clip(large * totals, low, high))


def apply_quotas(weights: pd.Series, config: AppConfig) -> pd.Series:
    """Gewichte innerhalb der Quoten; ohne Quoten oder ohne Verletzung unverändert."""
    bounds = group_bounds(config)
    if not bounds:
        return weights
    out = weights.copy()
    if bounds.get(CASH_GROUP, (0.0, 1.0))[0] > 0 and "cash" not in out.index:
        out["cash"] = 0.0
    totals = group_totals(out, config)
    low = np.array([bounds.get(str(g), (0.0, 1.0))[0] for g in totals.index])
    groups = {a: config.universe.assets[str(a)].group for a in out.index}
    high = np.array(
        [
            min(
                bounds.get(str(g), (0.0, 1.0))[1],
                group_capacity(config, [str(a) for a in out.index if groups[a] == g]),
            )
            for g in totals.index
        ]
    )
    values = totals.to_numpy(dtype=float)
    if (values >= low - 1e-12).all() and (values <= high + 1e-12).all():
        return out
    wanted = pd.Series(_fit(np.maximum(values, 1e-9), low, high), index=totals.index)
    if (low > high + 1e-9).any() or abs(float(wanted.sum()) - 1.0) > 1e-6:
        raise ValueError(
            "Die Quoten lassen sich mit den verfügbaren Anlagen nicht erfüllen. Bitte unter „Mein "
            "Profil“ anpassen."
        )
    caps = config.base.constraints.get("max_weight", {})
    for name in totals.index:
        members = [a for a in out.index if groups[a] == name]
        held = out[members]
        share = held / held.sum() if held.sum() > 0 else pd.Series(1.0 / len(members), held.index)
        part = share * float(wanted[name])
        for asset in members:  # Obergrenzen wie Bitcoin 3 % gelten auch in einer größeren Gruppe
            rest = [a for a in members if a != asset]
            excess = float(part[asset]) - float(caps.get(asset, 1.0))
            if excess > 0 and rest and float(part[rest].sum()) > 0:
                part[asset] -= excess
                part[rest] += excess * part[rest] / part[rest].sum()
        out[members] = part
    return out / out.sum()


def limit_tilt(
    tilt: np.ndarray, start: np.ndarray, assets: list[str], config: AppConfig
) -> np.ndarray:
    """Kürzt die Makro-Anpassung nur dort, wo eine Quote sie nicht zulässt (E-168).

    Will eine Gruppe über ihre Grenze, wird in dieser Gruppe die drängende Seite gekürzt;
    Verschiebungen innerhalb der Gruppe und zwischen den übrigen bleiben. Danach wird die größere
    der beiden Seiten angeglichen, bis die Summe null ist. Es wird nur gekürzt: Kein Vorzeichen
    ändert sich, und die Schritte enden, weil jeder die Anpassung verkleinert.
    """
    bounds = group_bounds(config)
    if not bounds:
        return tilt
    names = np.array([config.universe.assets[a].group for a in assets], dtype=object)
    room = []
    for name, (low, high) in bounds.items():
        members = names == name
        now = float(start[members].sum())
        room.append((members, min(0.0, low - now), max(0.0, high - now)))
    out = np.asarray(tilt, dtype=float).copy()
    for _ in range(200):
        before = out.copy()
        for members, least, most in room:
            up = members & (out > 0)
            down = members & (out < 0)
            plus, minus = float(out[up].sum()), float(-out[down].sum())
            if plus - minus > most:
                out[up] *= (minus + most) / plus
            elif plus - minus < least:
                out[down] *= (plus - least) / minus
        plus, minus = float(out[out > 0].sum()), float(-out[out < 0].sum())
        if plus <= 1e-12 or minus <= 1e-12:
            return np.zeros_like(out)
        volume = min(plus, minus)
        out = np.where(out > 0, out * volume / plus, out * volume / minus)
        if np.abs(out - before).max() < 1e-13:
            break
    # Rest aus der endlichen Zahl von Schritten: alles gemeinsam kürzen
    share = 1.0
    for members, least, most in room:
        move = float(out[members].sum())
        if move > most + 1e-12:
            share = min(share, most / move)
        elif move < least - 1e-12:
            share = min(share, least / move)
    return out * share


def quota_step(
    current: np.ndarray,
    target: np.ndarray,
    groups: list[str],
    cash: np.ndarray,
    config: AppConfig,
    must_sell: np.ndarray,
) -> np.ndarray:
    """Vorgaben zuerst: Klassen in ``must_sell`` auf ihr Ziel, dann alle Quoten einhalten.

    Der Ausgleich eines Schritts kann eine andere Quote berühren; dann folgt ein weiterer. Jeder
    Schritt geht Richtung Ziel, das alle Quoten einhält, deshalb endet das nach wenigen Malen.
    """
    out = _one_quota_step(current, target, groups, cash, config, must_sell)
    for _ in range(20):
        following = _one_quota_step(out, target, groups, cash, config, must_sell)
        if np.allclose(following, out, atol=1e-12):
            break
        out = following
    return out


def _one_quota_step(
    current: np.ndarray,
    target: np.ndarray,
    groups: list[str],
    cash: np.ndarray,
    config: AppConfig,
    must_sell: np.ndarray,
) -> np.ndarray:
    """Kleinster Schritt Richtung Ziel, nach dem alle Gruppenquoten eingehalten sind (E-165).

    Gruppen über dem Maximum geben ab, Gruppen unter dem Minimum bekommen, jeweils anteilig zum
    Abstand der Klassen vom Ziel. Den Ausgleich tragen die übrigen Klassen, freies Geld zuerst.
    Keine Klasse entfernt sich von ihrem Ziel oder überspringt es.
    """
    over, under = np.maximum(current - target, 0.0), np.maximum(target - current, 0.0)
    sells, buys = np.where(must_sell, over, 0.0), np.zeros_like(current)
    names = np.array(groups, dtype=object)
    may_buy, may_sell = np.ones(len(names), dtype=bool), np.ones(len(names), dtype=bool)
    for name, (low, high) in group_bounds(config).items():
        members = names == name
        now, left = float((current - sells)[members].sum()), (over - sells)[members]
        if now > high + TOLERANCE and left.sum() > 0:
            sells[members] += left * min(1.0, (now - high) / float(left.sum()))
            may_buy &= ~members
        elif now < low - TOLERANCE and under[members].sum() > 0:
            share = min(1.0, (low - now) / float(under[members].sum()))
            buys[members] = under[members] * share
            may_sell &= ~members
    if sells.sum() + buys.sum() <= 1e-12:
        return current.copy()

    def fill(done: np.ndarray, room: np.ndarray, missing: float) -> float:
        """Verteilt ``missing`` anteilig auf ``room``; liefert, was übrig bleibt."""
        total = float(room.sum())
        if missing <= 1e-12 or total <= 1e-12:
            return max(0.0, missing)
        part = min(1.0, missing / total)
        done += room * part
        return missing - total * part

    gap = float(sells.sum() - buys.sum())
    if gap > 0:
        fill(buys, np.where(may_buy, under - buys, 0.0), gap)
    else:
        rest = fill(sells, np.where(may_sell & cash, over - sells, 0.0), -gap)
        fill(sells, np.where(may_sell & ~cash, over - sells, 0.0), rest)
    volume = min(float(sells.sum()), float(buys.sum()))
    if volume <= 1e-12:
        return current.copy()
    return np.asarray(current - sells * volume / sells.sum() + buys * volume / buys.sum())


def within_quotas(
    weights: np.ndarray, start: np.ndarray, groups: list[str], config: AppConfig
) -> bool:
    """Hält ``weights`` alle Quoten ein, oder ist es zumindest nicht schlechter als ``start``?"""
    names = np.array(groups, dtype=object)
    for name, (low, high) in group_bounds(config).items():
        members = names == name
        before, after = float(start[members].sum()), float(weights[members].sum())
        if after > max(high, before) + 1e-9 or after < min(low, before) - 1e-9:
            return False
    return True


def straight_step(
    start: np.ndarray, target: np.ndarray, cash: np.ndarray, sells_left: float
) -> np.ndarray:
    """Schritt auf gerader Linie zum Ziel, begrenzt durch die Verkäufe ``sells_left`` (E-171).

    Weil Start und Ziel die Quoten einhalten, gilt das auch für jeden Punkt dazwischen. Alle
    Klassen bewegen sich mit, deshalb kommt das Portfolio immer beim Ziel an.
    """
    delta = target - start
    sells = float(np.where(cash, 0.0, np.maximum(-delta, 0.0)).sum())
    share = 1.0 if sells <= 1e-12 else min(1.0, max(0.0, sells_left) / sells)
    return np.asarray(start + share * delta)


def foreign_share(weights: pd.Series, config: AppConfig) -> float:
    """Ungesicherter Fremdwährungsanteil (alles außer der Basiswährung)."""
    total = 0.0
    for asset, weight in weights.fillna(0.0).items():
        spec = config.universe.assets[str(asset)]
        if not spec.hedged:
            foreign = [v for k, v in spec.fx_exposure.items() if k != config.currency.base]
            total += float(weight) * float(sum(foreign))
    return total


def hedge_plan(weights: pd.Series, excess: float, config: AppConfig) -> str:
    """Welche Positionen abzusichern sind (E-168).

    Zuerst Klassen, für die gesicherte Anteilsklassen verbreitet sind, darin die größte zuerst.
    """
    from navigator.allocation.base import WORLD, WORLD_NAME, world_members  # base braucht quotas

    open_parts = {}
    for asset, weight in weights.fillna(0.0).items():
        spec = config.universe.assets[str(asset)]
        if spec.hedged:
            continue
        foreign = sum(v for k, v in spec.fx_exposure.items() if k != config.currency.base)
        if weight * foreign > 5e-4:
            open_parts[str(asset)] = float(weight * foreign)
    names = {a: config.universe.assets[a].name.split(" (")[0] for a in open_parts}
    held = weights.fillna(0.0).astype(float).to_dict()
    members = [a for a in world_members(config) if a in open_parts]
    if members:  # die Regionen stecken in einem Weltfonds (E-179)
        open_parts[WORLD] = sum(open_parts.pop(a) for a in members)
        held[WORLD] = sum(float(held.get(a, 0.0)) for a in world_members(config))
        names[WORLD] = WORLD_NAME.split(" (")[0]
    common = {a: s.hedge_common for a, s in config.universe.assets.items()} | {WORLD: True}
    texts, missing, rare = [], excess, []
    for asset, part in sorted(open_parts.items(), key=lambda x: (not common[x[0]], -x[1])):
        if missing <= 5e-4:
            break
        done = min(part, missing)
        missing -= done
        share = done / part * float(held[asset])
        texts.append(f"{names[asset]} {share * 100:.1f} %".replace(".", ","))
        if not common[asset]:
            rare.append(names[asset])
    note = " (" + ", ".join(rare) + ": gesicherte Anteilsklassen sind selten)" if rare else ""
    return ", ".join(texts) + note


def quota_table(weights: pd.Series, config: AppConfig) -> pd.DataFrame:
    """Je Quote: Vorgabe, Zielwert und Ergebnis; leer ohne Quoten."""
    rows = []
    totals = group_totals(weights, config)
    for name, (low, high) in config.base.quotas.items():
        value = foreign_share(weights, config) if name == CURRENCY else float(totals.get(name, 0.0))
        fits = low - 1e-9 <= value <= high + 1e-9
        result = "eingehalten"
        if not fits:
            result = "verletzt"
            if name == CURRENCY and value > high:
                result = f"{(value - high) * 100:.1f} % des Vermögens absichern".replace(".", ",")
        rows.append(
            {
                "Quote": name + (" (ungesichert)" if name == CURRENCY else ""),
                "mindestens %": low * 100,
                "höchstens %": high * 100,
                "Ziel %": value * 100,
                "Ergebnis": result,
            }
        )
    return pd.DataFrame(rows)
