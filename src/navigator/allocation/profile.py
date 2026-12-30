"""Anlegerprofil: Welche Mischung passt zu Verlustgrenze, Renditewunsch und Anlagedauer? (E-116)

Die Profile sind feste Mischungen aus ``base.yaml``. Dieses Modul ordnet ihnen Kennzahlen aus dem
Rückblick zu und schlägt das Profil mit dem kleinsten Risiko vor, das den Renditewunsch erreicht. Es
ersetzt keine Geeignetheitsprüfung.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from navigator.config import AppConfig
from navigator.formatting import pct

LOSS_MARGIN = 1.25
"""Zuschlag auf den größten Verlust im Rückblick: Die Zukunft kann schlechter sein."""

PREMIUM_LOW = 0.5
"""Vorsichtige Annahme: Nur die Hälfte des früheren Vorsprungs vor dem Geldmarkt kommt wieder."""


REAL = "Rendite nach Inflation"
PREMIUM_PLAIN = "Vorsprung ohne Bitcoin"
FUND_COSTS = 0.0025
"""Laufende Fondskosten pro Jahr, gerundet aus den Beispielfonds; der Backtest enthält sie nur zum
Teil. Die Erwartung zieht sie ganz ab (E-191)."""


def inflation_rate(prices: pd.Series, index: pd.Index) -> float:
    """Inflation pro Jahr im Zeitraum ``index`` (Verbraucherpreise je Monatsende).

    ``nan``, wenn die Preisreihe weniger als neun Zehntel des Zeitraums abdeckt.
    """
    if prices.empty or not len(index):
        return float("nan")
    monthly = prices.resample("ME").last().dropna()
    part = monthly[
        (monthly.index >= index[0] - pd.offsets.MonthEnd(1)) & (monthly.index <= index[-1])
    ]
    months = 0 if part.empty else round((part.index[-1] - part.index[0]).days / 30.4375)
    if months < 0.9 * len(index):
        return float("nan")
    return float((part.iloc[-1] / part.iloc[0]) ** (12.0 / months) - 1.0)


def profile_statistics(
    returns: pd.Series, cash: pd.Series, prices: pd.Series | None = None
) -> dict[str, float]:
    """Kennzahlen eines Profils (Monatsrenditen nach Kosten), Anteile als Dezimalzahl."""
    r = returns.dropna()
    years = len(r) / 12.0
    wealth = (1 + r).cumprod()
    annual = float(wealth.iloc[-1] ** (1 / years) - 1)
    safe = float((1 + cash.reindex(r.index).fillna(0.0)).prod() ** (1 / years) - 1)
    peak = wealth.cummax().clip(lower=1.0)
    under = (wealth < peak - 1e-12).to_numpy()
    longest = run = 0
    for below in under:
        run = run + 1 if below else 0
        longest = max(longest, run)
    inflation = float("nan") if prices is None else inflation_rate(prices, r.index)
    return {
        "Rendite p. a.": annual,
        "Vorsprung vor Geldmarkt": annual - safe,
        "Volatilität": float(r.std() * np.sqrt(12)),
        "Größter Verlust": float((wealth / peak - 1).min()),
        "Schlechteste 12 M.": float((1 + r).rolling(12).apply(np.prod, raw=True).min() - 1),
        "Längste Durststrecke (Monate)": float(longest),
        REAL: (1.0 + annual) / (1.0 + inflation) - 1.0,
    }


def expected_range(premium: float, cash_rate: float) -> tuple[float, float]:
    """Grobe Spanne der künftigen Rendite: Geldmarkt plus halber bis ganzer Vorsprung.

    Die laufenden Fondskosten sind abgezogen.
    """
    low, high = sorted((cash_rate + PREMIUM_LOW * premium, cash_rate + premium))
    return low - FUND_COSTS, high - FUND_COSTS


def careful_premium(statistics: pd.DataFrame, profile: str) -> float:
    """Früherer Vorsprung vor dem Geldmarkt ohne Bitcoin; dessen Anstieg wiederholt sich kaum."""
    column = PREMIUM_PLAIN if PREMIUM_PLAIN in statistics.columns else "Vorsprung vor Geldmarkt"
    return float(statistics.loc[profile, column])


@dataclass(frozen=True)
class Answers:
    """Antworten auf die drei Profilfragen mit Datum und Vorschlag (E-195)."""

    loss: int  # Rückgang in %, den der Anleger aushält
    wanted: float  # Renditewunsch in % pro Jahr
    years: int
    day: str = ""  # JJJJ-MM-TT
    proposal: str = ""  # vorgeschlagenes Profil


@dataclass
class Suggestion:
    """Vorschlag und Begründung."""

    profile: str | None
    reasons: list[str] = field(default_factory=list)
    conflict: str = ""


def possible_loss(
    statistics: pd.DataFrame, profile: str, today: Mapping[str, float] | None = None
) -> float:
    """Möglicher Rückgang eines Profils: der größere von zwei Werten (E-208).

    1. Größter Rückgang im Backtest, um ein Viertel erhöht. Dort änderten sich die Gewichte.
    2. Größter Rückgang der heutigen Gewichte über die ganze Historie (``today``).
    """
    loss = -float(statistics.loc[profile, "Größter Verlust"]) * LOSS_MARGIN
    return max(loss, float(np.nan_to_num((today or {}).get(profile, 0.0))))


def over_limit(
    config: AppConfig,
    statistics: pd.DataFrame,
    profile: str,
    answers: Answers | None,
    today: Mapping[str, float] | None = None,
) -> str:
    """Warnung, wenn ``profile`` nicht zu den gespeicherten Angaben passt; sonst leer (E-208)."""
    if answers is None or profile not in statistics.index:
        return ""
    chosen, parts = config.base.profiles[profile], []
    loss = possible_loss(statistics, profile, today)
    if round(loss * 100) > answers.loss:
        parts.append(
            f"Möglich ist ein Rückgang von rund {pct(loss, 0)}, aushalten willst du höchstens "
            f"{answers.loss} %."
        )
    if chosen.min_years > answers.years:
        parts.append(
            f"Es braucht mindestens {chosen.min_years} Jahre Zeit, angegeben hast du "
            f"{answers.years}."
        )
    if not parts:
        return ""
    return f"**„{chosen.label}“ passt nicht zu deinen Angaben.** " + " ".join(parts)


def suggest_profile(
    config: AppConfig,
    statistics: pd.DataFrame,
    loss_limit: float,
    wanted_return: float,
    years: int,
    cash_rate: float,
    today: Mapping[str, float] | None = None,
) -> Suggestion:
    """Ruhigstes Profil, das den Renditewunsch innerhalb von Verlustgrenze und Dauer erreicht.

    ``statistics`` hat eine Zeile je Profil (Schlüssel aus ``base.yaml``). Verlust und Dauer sind
    Grenzen, die Rendite ist ein Wunsch: Passt sie nicht dazu, wird das gesagt und nicht das
    Risiko erhöht. ``today`` nennt je Profil den Rückgang der heutigen Gewichte (``possible_loss``).
    """
    fits, reasons = [], []
    for key, profile in config.base.profiles.items():
        if key not in statistics.index:
            continue
        loss = possible_loss(statistics, key, today)
        if round(loss * 100) > round(loss_limit * 100):  # so genau, wie es angezeigt wird
            reasons.append(
                f"{profile.label}: möglicher Rückgang rund {pct(loss, 0)}, mehr als deine Grenze."
            )
        elif profile.min_years > years:
            reasons.append(f"{profile.label}: braucht mindestens {profile.min_years} Jahre Zeit.")
        else:
            fits.append(key)
    if not fits:
        return Suggestion(
            None,
            reasons,
            "Zu diesen Angaben passt kein Profil. Geld, das bald gebraucht wird oder kaum "
            "schwanken darf, gehört auf Tages- oder Festgeld.",
        )
    order = sorted(fits, key=lambda k: float(statistics.loc[k, "Volatilität"]))
    ranges = {k: expected_range(careful_premium(statistics, k), cash_rate) for k in order}
    if np.isnan(cash_rate):  # vor dem ersten Lauf ist der heutige Geldmarktzins unbekannt
        premium = {k: careful_premium(statistics, k) for k in order}
        reasons.append("Den Renditewunsch prüft das Tool nach dem ersten Datenlauf.")
        return Suggestion(max(order, key=lambda k: float(premium[k])), reasons)
    best = max(order, key=lambda k: ranges[k][1])
    enough = [k for k in order if ranges[k][0] >= wanted_return]
    if enough:  # nicht mehr Risiko als nötig
        low, high = ranges[enough[0]]
        why = (
            f"Es ist das ruhigste Profil, das deinen Renditewunsch von {pct(wanted_return)} "
            "auch bei "
            f"vorsichtiger Annahme erreicht (grob {pct(low)} bis {pct(high)}, ohne Bitcoin-Gewinne "
            "und nach Fondskosten)."
        )
        if len(enough) > 1:
            more = " und ".join(config.base.profiles[k].label for k in enough[1:])
            why += f" {more} würde auch passen, schwankt aber stärker."
        return Suggestion(enough[0], [why, *reasons])
    low, high = ranges[best]
    conflict = ""
    if high < wanted_return:
        conflict = (
            f"Dein Renditewunsch von {pct(wanted_return)} liegt über dem, was dieses Profil "
            f"grob erwarten lässt ({pct(low)} bis {pct(high)}). Mehr Rendite gäbe es "
            "nur mit größeren Verlusten oder mehr Zeit."
        )
    else:
        conflict = (
            f"Dein Renditewunsch von {pct(wanted_return)} ist mit diesem Profil möglich, aber "
            f"nicht vorsichtig gerechnet: Grob sind {pct(low)} bis {pct(high)} pro Jahr zu "
            "erwarten (ohne Bitcoin-Gewinne und nach Fondskosten). "
            + (
                "Mehr gäbe es nur mit größeren Verlusten oder mehr Zeit."
                if reasons
                else "Vorsichtig gerechnet erreicht ihn keines der Profile."
            )
        )
    return Suggestion(best, reasons, conflict)
