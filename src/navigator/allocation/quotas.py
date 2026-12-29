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


def quota_problem(config: AppConfig, quotas: dict[str, tuple[float, float]]) -> str | None:
    """Verständliche Meldung, wenn die Quoten nicht erfüllbar sind."""
    groups = group_names(config)
    usable = {
        a.group for k, a in config.universe.enabled_assets().items() if k not in config.base.exclude
    }
    low_sum = high_sum = 0.0
    for name, (low, high) in quotas.items():
        if name not in groups and name != CURRENCY:
            return f"Unbekannte Gruppe in den Quoten: {name}."
        if not 0 <= low <= high <= 1:
            return f"{name}: Mindestens und höchstens müssen zwischen 0 und 100 % liegen."
        if name not in usable and low > 0 and name != CURRENCY:
            return (
                f"{name}: Alle Anlagen dieser Gruppe sind ausgeschlossen, ein Minimum geht nicht."
            )
    for name in groups:
        low, high = quotas.get(name, (0.0, 1.0))
        low_sum += low
        high_sum += high if name in usable else 0.0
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
    high = np.array([bounds.get(str(g), (0.0, 1.0))[1] for g in totals.index])
    values = totals.to_numpy(dtype=float)
    if (values >= low - 1e-12).all() and (values <= high + 1e-12).all():
        return out
    wanted = pd.Series(_fit(np.maximum(values, 1e-9), low, high), index=totals.index)
    if abs(float(wanted.sum()) - 1.0) > 1e-6:
        raise ValueError(
            "Die Quoten lassen sich mit den verfügbaren Anlagen nicht erfüllen. Bitte unter „Mein "
            "Profil“ anpassen."
        )
    groups = {a: config.universe.assets[str(a)].group for a in out.index}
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


def tilt_share(tilt: np.ndarray, start: np.ndarray, assets: list[str], config: AppConfig) -> float:
    """Größter Anteil der Makro-Anpassung (0 bis 1), der alle Quoten einhält."""
    share = 1.0
    for name, (low, high) in group_bounds(config).items():
        members = np.array([config.universe.assets[a].group == name for a in assets])
        now, move = float(start[members].sum()), float(tilt[members].sum())
        if move > 1e-12:
            share = min(share, max(0.0, high - now) / move)
        elif move < -1e-12:
            share = min(share, max(0.0, now - low) / -move)
    return share


def foreign_share(weights: pd.Series, config: AppConfig) -> float:
    """Ungesicherter Fremdwährungsanteil (alles außer der Basiswährung)."""
    total = 0.0
    for asset, weight in weights.fillna(0.0).items():
        spec = config.universe.assets[str(asset)]
        if not spec.hedged:
            foreign = [v for k, v in spec.fx_exposure.items() if k != config.currency.base]
            total += float(weight) * float(sum(foreign))
    return total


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
