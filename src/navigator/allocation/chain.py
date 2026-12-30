"""Additive Empfehlungskette (Spezifikation 7.2 bis 7.4, Fassung vom 28.12.2026).

    Ziel = Basis + Overlay-Verschiebung + Regime-Tilt

Der Regime-Tilt je Klasse folgt allein aus der Makrosicht:

    Signal   = Σ_q (P(q) − ¼) · E(Klasse, q)          E aus ``regime_map.yaml`` (−2 … +2)
    Roh-Tilt = Skalierung · Überzeugung · Signal / 2 · Grenze der Klasse

Die Basis verteilt das Risiko gleichmäßig auf die vier Umfelder; sie ist die passende Antwort,
wenn alle vier gleich wahrscheinlich sind. Deshalb zählt nur die Abweichung von ¼. Danach wird
der Tilt begrenzt (Grenze je Klasse, kein Gewicht unter null, Obergrenzen), die größere der
beiden Seiten (Über- bzw. Untergewichte) anteilig gekürzt, bis die Summe null ist, und alles
gemeinsam gestaucht, falls der Tracking Error die Grenze überschreitet. Kürzen und Stauchen
ändern nie ein Vorzeichen: Jede Abweichung lässt sich ohne Rest auf die vier Quadranten und das
Overlay zurückführen (E-90).

Die Umschichtung vom Ist-Portfolio zum Ziel (No-Trade-Band, Umschlaggrenze) ist ein eigener
Schritt (``rebalance``) und verändert die Zielgewichte nicht (E-91).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from navigator.allocation.base import BaseAllocation, world_members
from navigator.allocation.overlay import OverlayResult, asset_cap, usd_share
from navigator.allocation.quotas import (
    CURRENCY,
    apply_quotas,
    foreign_share,
    group_bounds,
    group_totals,
    hedge_plan,
    limit_tilt,
)
from navigator.config import QUADRANTS, AppConfig
from navigator.formatting import de, pct, pp

QUADRANT_LABELS = {
    "disinflationary_boom": "Disinflationärer Aufschwung",
    "reflation": "Reflation / Überhitzung",
    "deflationary_bust": "Deflationäre Rezession",
    "stagflation": "Stagflation",
}
NEUTRAL = 1.0 / len(QUADRANTS)


# --------------------------------------------------------------------- Bausteine
def expectation_matrix(config: AppConfig, assets: list[str]) -> np.ndarray:
    """Erwartungsvektoren (4.4) als Matrix Klassen × Quadranten, Werte −2 bis +2."""
    exp = config.regime_map.expectations
    out = np.array([[float(exp.get(a, {}).get(q, 0)) for q in QUADRANTS] for a in assets])
    if share := _world_shares(config, assets):  # ein Weltfonds hat eine gemeinsame Erwartung
        rows = list(share)
        out[rows] = np.array(list(share.values())) @ out[rows]
    return out


def _world_shares(config: AppConfig, assets: list[str]) -> dict[int, float]:
    """Zeilen der Aktienregionen in einem Weltfonds mit ihrem Marktanteil; sonst leer (E-168)."""
    members = [a for a in world_members(config) if a in assets]
    total = sum(config.base.equity_mix[a] for a in members)
    return {assets.index(a): config.base.equity_mix[a] / total for a in members}


def tilt_limits(config: AppConfig, assets: list[str]) -> np.ndarray:
    """Größte Abweichung je Klasse (Anteil), kleinere Grenze für kleine Klassen."""
    out = config.base.outputs["tilts"]
    small = set(out.get("small_classes", []))
    limit, limit_small = float(out.get("limit_pp", 10.0)), float(out.get("limit_small_pp", 5.0))
    # Der Geldmarktanteil gehört zum Anlegerprofil und bleibt fest (E-116)
    values = [0.0 if a == "cash" else limit_small if a in small else limit for a in assets]
    return np.array(values) / 100.0


def caps_array(config: AppConfig, assets: list[str]) -> np.ndarray:
    """Obergrenze je Klasse (1, wenn keine gesetzt ist)."""
    caps = [asset_cap(config, a) for a in assets]
    return np.array([1.0 if c is None else c for c in caps])


def tilt_core(
    expectations: np.ndarray,
    probs: np.ndarray,
    conviction: float,
    scale: float,
    limits: np.ndarray,
    start: np.ndarray,
    caps: np.ndarray,
    cov: np.ndarray,
    te_max: float,
) -> np.ndarray:
    """Regime-Tilt je Klasse und Quadrant (Klassen × 4); Zeilensumme = Tilt der Klasse.

    ``start`` sind die Gewichte vor dem Tilt (Basis plus Overlay).
    """
    contributions = expectations * (probs - NEUTRAL)
    signal = contributions.sum(axis=1)
    raw = scale * conviction * signal / 2.0 * limits
    lower = -np.minimum(limits, start)
    upper = np.maximum(0.0, np.minimum(limits, caps - start))
    tilt = np.clip(raw, lower, upper)
    plus, minus = tilt[tilt > 0].sum(), -tilt[tilt < 0].sum()
    if plus <= 0 or minus <= 0:
        return np.zeros_like(contributions)
    volume = min(plus, minus)
    tilt = np.where(tilt > 0, tilt * volume / plus, tilt * volume / minus)
    te = float(np.sqrt(max(tilt @ cov @ tilt, 0.0)))
    if te > te_max:
        tilt = tilt * te_max / te
    factor = np.divide(tilt, signal, out=np.zeros_like(tilt), where=np.abs(signal) > 1e-12)
    return np.asarray(contributions * factor[:, None])


CAP_TOLERANCE = 0.005
NEW_POSITION = 0.005
"""Ab diesem Zielgewicht wird eine Klasse gekauft, die noch ganz fehlt, auch wenn der Abstand unter
dem No-Trade-Band liegt (E-198)."""
"""So weit darf eine Klasse durch Kursbewegungen über ihrer Obergrenze liegen (E-153)."""


def rebalance_core(
    current: np.ndarray,
    target: np.ndarray,
    caps: np.ndarray,
    band: float,
    turnover_max: float,
    cash: np.ndarray | None = None,
    spent: float = 0.0,
) -> np.ndarray:
    """Neue Gewichte nach No-Trade-Band und Umschlaggrenze.

    Liegt keine Klasse mindestens ``band`` vom Ziel entfernt (und keine über ihrer Obergrenze),
    wird nicht gehandelt. Eine Klasse, die noch ganz fehlt, zählt schon ab ``NEW_POSITION``; sonst
    fehlten kleine Zielgewichte auf Dauer (E-198). Die betroffenen Klassen gehen auf ihr Ziel. Die
    Gegenseite kommt aus den übrigen Klassen, die ohnehin in diese Richtung vom Ziel abweichen,
    anteilig zu ihrem Abstand; keine Klasse entfernt sich dadurch von ihrem Ziel oder überspringt
    es.
    Freies Geld (Cash über dem Ziel) geht zuerst und vollständig in die Untergewichte; dafür muss
    nichts verkauft werden (E-136). Noch davor werden Klassen über ihrer Obergrenze vollständig auf
    ihr Ziel gebracht, auch über die Umschlaggrenze hinaus; ausgeschlossene Klassen haben die
    Obergrenze null (E-140). Umschlag = Verkäufe ohne Cash; was nach diesen Pflichtverkäufen und
    nach ``spent`` (im Quartal schon verkauft) übrig ist, begrenzt den restlichen Schritt.
    """

    slack = np.where(caps > 0, CAP_TOLERANCE, 1e-9)

    def outside(delta: np.ndarray, weights: np.ndarray) -> np.ndarray:
        missing_class = (weights <= 5e-4) & (target >= NEW_POSITION - 1e-12)
        if cash is not None:
            missing_class &= ~cash
        out = (np.abs(delta) >= band - 1e-12) | (weights > caps + slack) | missing_class
        return np.asarray(out & (np.abs(delta) > 1e-12))

    delta = target - current
    movers = outside(delta, current)
    if not movers.any():
        return current.copy()
    over = np.where(current > caps + slack, np.maximum(-delta, 0.0), 0.0)
    if over.sum() > 1e-12:
        wanted = np.maximum(delta, 0.0)
        current = current - over + wanted * min(1.0, float(over.sum() / wanted.sum()))
        spent += float(over.sum())
        delta = target - current
        movers = outside(delta, current)
        if not movers.any():
            return np.asarray(current)
    if cash is not None:
        free = np.where(cash, np.maximum(-delta, 0.0), 0.0)
        missing = np.where(cash, 0.0, np.maximum(delta, 0.0))
        if free.sum() > 1e-12 and missing.sum() > 1e-12:
            share = min(1.0, float(missing.sum() / free.sum()))
            current = current - free * share + missing * (free.sum() * share / missing.sum())
            delta = target - current
            movers = outside(delta, current)
            if not movers.any():
                return np.asarray(current)
    step = np.where(movers, delta, 0.0)
    gap = -float(step.sum())
    if abs(gap) > 1e-12:
        funders = ~movers & (np.sign(delta) == np.sign(gap))
        room = float(np.abs(delta[funders]).sum())
        if room > 0:
            step[funders] = delta[funders] * min(1.0, abs(gap) / room)
    sells = np.where(step < 0, -step, 0.0)
    if cash is not None:
        sells = np.where(cash, 0.0, sells)
    turnover = float(sells.sum())
    if turnover_max > 0:
        left = max(0.0, turnover_max - spent)
        if turnover > left:
            step = step * left / turnover
    return np.asarray(current + step)


def settle_tilt(
    by_quadrant: np.ndarray,
    start: np.ndarray,
    cov: np.ndarray,
    te_max: float,
    assets: list[str],
    config: AppConfig,
) -> np.ndarray:
    """Letzte Regeln für die Anpassung: Weltfonds bleibt ein Fonds, Quoten halten (E-168)."""
    out = by_quadrant
    if share := _world_shares(config, assets):  # Regionen eines Fonds bewegen sich gemeinsam
        rows = list(share)
        held = start[rows] / start[rows].sum() if start[rows].sum() > 0 else 0.0
        out = out.copy()
        out[rows] = np.outer(held, out[rows].sum(axis=0))
    total = out.sum(axis=1)
    limited = limit_tilt(total, start, assets, config)
    if limited is not total:
        factor = np.divide(limited, total, out=np.zeros_like(total), where=np.abs(total) > 1e-15)
        out = out * factor[:, None]
        total = limited
    if out is by_quadrant:
        return out
    te = float(np.sqrt(max(total @ cov @ total, 0.0)))
    return out * te_max / te if te > te_max else out


# --------------------------------------------------------------------- Zielgewichte
@dataclass
class Target:
    """Zielgewichte samt vollständiger Zerlegung und Prüfungen."""

    weights: pd.Series
    parts: pd.DataFrame  # Basis, Overlay, je Quadrant, Regime, Ziel
    signal: pd.Series
    tracking_error: float  # des Regime-Tilts gegenüber Basis plus Overlay
    volatility: float
    checks: dict[str, bool]
    usd_exposure: float = 0.0
    usd_cap: float | None = None
    notes: list[str] = field(default_factory=list)
    quota_share: float = 1.0  # so viel der Anpassung lassen die Quoten übrig
    quota_cut: pd.Series | None = None  # Kürzung durch die Quoten je Klasse

    @property
    def active(self) -> pd.Series:
        """Abweichung des Ziels von der Basis."""
        return self.weights - self.parts["Basis"]


def build_target(
    base: BaseAllocation,
    config: AppConfig,
    probs: pd.Series,
    conviction: float,
    overlay: OverlayResult | None = None,
    scale_factor: float = 1.0,
) -> Target:
    """Ziel = Basis + Overlay-Verschiebung + Regime-Tilt."""
    assets = list(base.cov.index)
    b = base.weights.reindex(assets).fillna(0.0).to_numpy()
    b = b / b.sum()
    start = b if overlay is None else overlay.weights.reindex(assets).fillna(0.0).to_numpy()
    start = start / start.sum()
    if overlay is not None and config.base.quotas:  # auch der Schuldenzyklus hält die Quoten ein
        start = apply_quotas(pd.Series(start, index=assets), config).to_numpy()
    p = probs.reindex(list(QUADRANTS)).fillna(0.0).to_numpy(dtype=float)
    p = p / p.sum() if p.sum() > 0 else np.full(len(QUADRANTS), NEUTRAL)
    expectations = expectation_matrix(config, assets)
    limits, caps = tilt_limits(config, assets), caps_array(config, assets)
    te_max = float(config.base.outputs["target_weights"].get("tracking_error_max", 0.03))
    scale = float(config.base.outputs["tilts"].get("scale", 1.0)) * scale_factor
    cov = base.cov.to_numpy()
    by_quadrant = tilt_core(
        expectations, p, float(np.clip(conviction, 0, 1)), scale, limits, start, caps, cov, te_max
    )
    wanted = 0.5 * float(np.abs(by_quadrant.sum(axis=1)).sum())
    free = by_quadrant.sum(axis=1)
    by_quadrant = settle_tilt(by_quadrant, start, cov, te_max, assets, config)
    tilt = by_quadrant.sum(axis=1)
    weights = start + tilt
    parts = pd.DataFrame({"Basis": b, "Overlay": start - b}, index=pd.Index(assets, name="asset"))
    for i, q in enumerate(QUADRANTS):
        parts[q] = by_quadrant[:, i]
    parts["Regime"] = tilt
    parts["Ziel"] = weights
    te = float(np.sqrt(max(tilt @ cov @ tilt, 0.0)))
    checks = {
        "Summe 100 %": abs(float(weights.sum()) - 1.0) < 1e-9,
        "kein Gewicht unter null": bool((weights >= -1e-12).all()),
        "Obergrenzen": bool((weights <= caps + 1e-9).all()),
        "Tracking Error": te <= te_max + 1e-9,
        "Zerlegung ohne Rest": bool(
            np.allclose(
                parts[["Basis", "Overlay", *QUADRANTS]].to_numpy().sum(axis=1), weights, atol=1e-12
            )
        ),
    }
    series = pd.Series(weights, index=assets)
    if bounds := group_bounds(config):
        totals = group_totals(series, config)
        checks["Quoten"] = all(
            low - 1e-6 <= float(totals.get(g, 0.0)) <= high + 1e-6
            for g, (low, high) in bounds.items()
        )
    result = Target(
        weights=series,
        parts=parts,
        signal=pd.Series(expectations @ (p - NEUTRAL), index=assets),
        tracking_error=te,
        volatility=float(np.sqrt(weights @ cov @ weights)),
        checks=checks,
        usd_exposure=usd_share(series, config),
    )
    if config.base.quotas and wanted > 1e-9:
        result.quota_share = 0.5 * float(np.abs(tilt).sum()) / wanted
        result.quota_cut = pd.Series(np.abs(free) - np.abs(tilt), index=assets)
    if text := quota_risk_text(base):
        result.notes.append(text)
    foreign_max = config.base.quotas.get(CURRENCY, (0.0, 1.0))[1]
    if (over := foreign_share(series, config) - foreign_max) > 1e-6:
        result.notes.append(
            f"Dein ungesicherter Fremdwährungsanteil läge bei {pct(foreign_max + over)}, erlaubt "
            f"sind {pct(foreign_max)}. Um {pct(over)} zu senken, halte gegen "
            f"{config.currency.base} abgesicherte Anteilsklassen: "
            + hedge_plan(series, over, config)
            + "."
        )
    if overlay is not None and overlay.usd_cap is not None:
        result.usd_cap = overlay.usd_cap
        excess = result.usd_exposure - overlay.usd_cap
        if excess > 1e-6:
            result.notes.append(
                f"USD-Anteil {pct(result.usd_exposure)} liegt über der Obergrenze des Overlays "
                f"({pct(overlay.usd_cap)}): bei {pct(excess)} des Portfolios das USD-Risiko gegen "
                f"{config.currency.base} absichern."
            )
    return result


def quota_risk_text(base: BaseAllocation) -> str:
    """Hinweis, wenn die Quoten das Risiko des Profils spürbar ändern (E-182)."""
    if base.stages is None or "Quoten" not in base.stages:
        return ""
    w = base.stages["Umsetzung"].reindex(base.cov.index).fillna(0.0).to_numpy(dtype=float)
    before, now = float(np.sqrt(w @ base.cov.to_numpy() @ w)), base.volatility()
    if abs(now - before) < 0.002:
        return ""
    more = "mehr" if now > before else "weniger"
    return (
        f"Deine Quoten verändern das Profil: Die geschätzte Schwankung der Basis liegt bei "
        f"{pct(now)} statt {pct(before)} pro Jahr, also {more} Risiko, als das Profil ohne Quoten "
        "hätte."
    )


# --------------------------------------------------------------------- Ampel und Begründung
def lights(target: Target, config: AppConfig) -> pd.Series:
    """Ampel aus der tatsächlichen Abweichung vom Basisgewicht (absolute Schwelle, E-92)."""
    limit = float(config.base.outputs["ampel"].get("threshold_pp", 1.0))
    active = (target.active * 100).round(1)  # wie angezeigt, damit −1,0 nicht gelb erscheint
    return pd.Series(
        np.where(active >= limit, "grün", np.where(active <= -limit, "rot", "gelb")),
        index=active.index,
    )


def _driver_text(quadrant: str, prob: float, expectation: float) -> str:
    label = QUADRANT_LABELS[quadrant]
    if prob > NEUTRAL:
        effect = "stützt" if expectation > 0 else "belastet"
        return f"{label} ist mit {pct(prob, 0)} wahrscheinlicher als neutral und {effect} sie"
    effect = "belasten" if expectation < 0 else "stützen"
    return f"{label} würde sie {effect}, ist aber unwahrscheinlicher als neutral ({pct(prob, 0)})"


def base_reason(asset: str, base: BaseAllocation, config: AppConfig) -> str:
    """Woher das Basisgewicht einer Klasse kommt: Umfelder, Schwankung, Profil, Umsetzung."""
    spec, profile = config.base, config.base.chosen_profile
    name = {k: a.name.split(" (")[0] for k, a in config.universe.assets.items()}
    if asset == "cash":
        text = f"Fester Anteil deines Profils {profile.label}" if profile.cash else "Geldmarkt"
        return text + (", an deine Quoten angepasst." if _moved(base, asset) else ".")
    region = asset in spec.equity_mix
    roles = [QUADRANT_LABELS[q] for q, members in spec.baskets.items() if asset in members]
    parts = []
    if region and spec.equity_split != "risiko":
        parts.append("Anteil nach der Marktgröße innerhalb der Aktien")
    elif roles:
        parts.append(
            "Eingeplant für "
            + ("das Umfeld " if len(roles) == 1 else "zwei Umfelder: ")
            + " und ".join(f"„{x}“" for x in roles)
        )
    if base.vols is not None and float(base.vols.get(asset, 0.0)) > 0:
        vol = float(base.vols[asset])
        parts.append(
            f"schwankt um rund {pct(vol, 0 if vol >= 0.03 else 1)} pro Jahr"
            + ("" if region and spec.equity_split != "risiko" else "; je ruhiger, desto mehr Geld")
        )
    if region and profile.equity:
        parts.append(f"enthält die Aktienbeimischung deines Profils {profile.label}")
    if spec.equity_split == "kompakt" and not region:
        held = (
            set(base.stages.index[base.stages["Profil"] > 5e-5])
            if base.stages is not None
            else set()
        )
        group = next((g for g in spec.compact_groups if asset in g), [])
        taken = [name[a] for a in group if a != asset and a in held]
        if taken:
            parts.append("übernimmt den Anteil von " + " und ".join(taken))
    if _moved(base, asset):
        parts.append("an deine Quoten angepasst")
    return ". ".join(x[0].upper() + x[1:] for x in parts) + "."


def _moved(base: BaseAllocation, asset: str) -> bool:
    if base.stages is None or asset not in base.stages.index:
        return False
    row = base.stages.loc[asset]
    return abs(float(row["Quoten"] - row["Umsetzung"])) >= 5e-4


def quiet_reason(signal: float, conviction: float, limit: float, quotas: bool = False) -> str:
    """Warum eine Klasse fast an der Basis bleibt: kein Signal oder gebremstes Signal (E-161)."""
    if limit <= 0:
        if quotas:
            return "Dieser Anteil folgt aus Profil und Quoten, nicht aus dem Umfeld"
        return "Dieser Anteil gehört zum Profil und bleibt fest"
    if abs(signal) / 2.0 * limit < 0.005:  # auch mit voller Stärke unter einem halben Punkt
        return "Das Umfeld gibt für diese Klasse keine klare Richtung vor"
    side = "eher für" if signal > 0 else "eher gegen"
    text = f"Die Makrodaten sprechen {side} diese Klasse (Signal {de(signal, 2, True)})"
    if conviction < 0.65:
        return (
            f"{text}, aber beide Methoden sind sich {conviction_word(conviction)} einig; das "
            "bremst "
            "die Anpassung fast vollständig"
        )
    return f"{text}, es fehlt aber eine Gegenseite, oder eine Grenze lässt nicht mehr zu"


def quota_reason(cut: float, config: AppConfig) -> str:
    """Hinweis, dass eine Quote die Anpassung dieser Klasse begrenzt."""
    if cut < 0.005:
        return ""
    names = ", ".join(
        f"{g} "
        + " und ".join(
            x
            for x in (
                f"mindestens {pct(low, 0)}" if low > 0 else "",
                f"höchstens {pct(high, 0)}" if high < 1 else "",
            )
            if x
        )
        for g, (low, high) in group_bounds(config).items()
    )
    return f"Deine Quoten ({names}) lassen hier {de(cut * 100)} Punkte weniger Anpassung zu"


def explain(
    target: Target,
    light: pd.Series,
    probs: pd.Series,
    config: AppConfig,
    overlay: OverlayResult | None,
    conviction: float = 1.0,
) -> pd.Series:
    """Klartext je Klasse: Richtung, Größe und die Treiber genau dieses Gewichts."""
    limits = dict(
        zip(target.weights.index, tilt_limits(config, list(target.weights.index)), strict=True)
    )
    p = probs.reindex(list(QUADRANTS)).fillna(0.0)
    p = p / p.sum() if p.sum() > 0 else p
    exp = config.regime_map.expectations
    head = {"grün": "Übergewichtet", "rot": "Untergewichtet", "gelb": "Nahe an der Basis"}
    out: dict[str, str] = {}
    for asset in target.weights.index:
        row = target.parts.loc[asset]
        text = head[str(light[asset])]
        reasons = []
        if abs(row["Regime"]) >= 0.0005:
            same = [q for q in QUADRANTS if row[q] * row["Regime"] > 0]
            same.sort(key=lambda q: -abs(float(row[q])))
            drivers = [
                _driver_text(q, float(p[q]), float(exp.get(str(asset), {}).get(q, 0)))
                for q in same[:2]
                if abs(row[q]) >= 0.25 * abs(row[same[0]])
            ]
            reasons.append(f"Regime {pp(row['Regime'])}: " + "; ".join(drivers))
        if abs(row["Overlay"]) >= 0.0005 and overlay is not None:
            why = overlay.reasons.get(str(asset), "")
            reasons.append(f"Schuldenzyklus {pp(row['Overlay'])}" + (f": {why}" if why else ""))
        if target.quota_cut is not None and (
            text_quota := quota_reason(float(target.quota_cut[asset]), config)
        ):
            reasons.append(text_quota)
        if not reasons:
            reasons.append(
                quiet_reason(
                    float(target.signal[asset]),
                    conviction,
                    float(limits[asset]),
                    bool(config.base.quotas),
                )
            )
        out[str(asset)] = f"{text}. " + ". ".join(reasons) + "."
    return pd.Series(out, dtype=object)


CONVICTION_NOTE = (
    "Verglichen wird Methode A (USA und Eurozone) mit Methode B, die nur US-Daten kennt. "
    "Entwickelt sich die Eurozone anders als die USA, sinkt der Wert auch ohne echten "
    "Widerspruch. "
    "Ein hoher Wert heißt Einigkeit, nicht Treffsicherheit."
)


def conviction_word(value: float) -> str:
    """Einigkeit der Methoden in Worten."""
    return "kaum" if value < 0.35 else "teilweise" if value < 0.65 else "weitgehend"


def clear_view(probs: pd.Series, distance: float = 0.1) -> bool:
    """Gibt es eine Richtung? Wachstum oder Inflation liegt mindestens 10 Punkte neben 50 %."""
    p = probs.reindex(list(QUADRANTS)).fillna(0.0).astype(float)
    growth = p["disinflationary_boom"] + p["reflation"]
    inflation = p["reflation"] + p["stagflation"]
    return bool(max(abs(growth - 0.5), abs(inflation - 0.5)) >= distance)


def opposed(prob_a: pd.Series | None, prob_b: pd.Series | None) -> float | None:
    """Kosinus der beiden Sichten auf die Umfelder: 1 gleich, −1 entgegengesetzt."""
    if prob_a is None or prob_b is None:
        return None
    a, b = (p.reindex(list(QUADRANTS)).to_numpy(dtype=float) - NEUTRAL for p in (prob_a, prob_b))
    size = float(np.linalg.norm(a) * np.linalg.norm(b))
    return float(a @ b) / size if np.isfinite(size) and size > 1e-12 else None


def agreement_words(cosine: float | None, conviction: float) -> str:
    """Einigkeit der Methoden als Satzteil; Gegensätze werden ausdrücklich genannt (E-152)."""
    if cosine is not None and cosine < -0.3:
        return "Die Methoden zeigen in entgegengesetzte Richtungen"
    return f"Die Methoden sind sich {conviction_word(conviction)} einig"


def situation_text(
    prob_a: pd.Series | None,
    prob_b: pd.Series | None,
    conviction: float,
    directional: bool = False,
) -> str:
    """Zwei bis vier Sätze zur Makrolage und dazu, was die Abweichungen klein oder groß macht."""
    parts = []
    cosine = opposed(prob_a, prob_b)
    unclear = prob_a is not None and not clear_view(prob_a)
    if prob_a is not None and prob_a.notna().any():
        top = str(prob_a.idxmax())
        value = float(prob_a[top])
        if value < 0.4:
            parts.append(
                "Methode A (Makrodaten USA und Eurozone) sieht kein klares Regime; am ehesten "
                f"„{QUADRANT_LABELS.get(top, top)}“ ({pct(value, 0)}, neutral wären 25 %)."
            )
        else:
            parts.append(
                "Methode A (Makrodaten USA und Eurozone) sieht vor allem "
                f"„{QUADRANT_LABELS.get(top, top)}“ ({pct(value, 0)})."
            )
    if prob_b is not None and prob_b.notna().any():
        top = str(prob_b.idxmax())
        parts.append(
            f"Methode B (Statistik, USA) sieht „{QUADRANT_LABELS.get(top, top)}“ "
            f"({pct(float(prob_b[top]), 0)})."
        )
    if directional:  # Stufen „ausgewogen“ und „stark“: Vergleich der bevorzugten Anlagen (E-109)
        common = 0.0 if cosine is None else cosine
        word = (
            "sehen weitgehend dasselbe"
            if common >= 0.7
            else "sehen teilweise dasselbe"
            if common >= 0.2
            else "haben kaum Gemeinsamkeiten"
            if common >= -0.3
            else "zeigen in entgegengesetzte Richtungen"
        )
        if unclear:
            parts.append("Ohne klare Richtung bleiben die Anpassungen klein.")
        parts.append(
            f"Beide Methoden {word}; die Anpassung wirkt mit {pct(conviction, 0)} ihrer Stärke "
            "(höherer Wert aus gemeinsamer Richtung und Ähnlichkeit der Wahrscheinlichkeiten; bei "
            "Widerspruch der kleinere wie bei „Zurückhaltend“)."
        )
        return " ".join(parts)
    if unclear:
        parts.append(
            "Ohne klare Richtung bleibt die Empfehlung nahe an der Basis. "
            f"{agreement_words(cosine, conviction)} (Überzeugung {de(conviction, 2)} von 1)."
        )
        return " ".join(parts)
    parts.append(
        f"{agreement_words(cosine, conviction)} (Überzeugung {de(conviction, 2)} von 1), "
        + (
            "deshalb bleibt die Empfehlung nahe an der Basis."
            if conviction < 0.35
            else "die Abweichungen von der Basis sind entsprechend bemessen."
        )
    )
    return " ".join(parts)
