"""Verlauf des eigenen Vermögens ohne Ein- und Auszahlungen, Vergleich mit der Basis (E-210).

Jede bestätigte Eingabe der Portfoliowerte ergibt einen Eintrag mit Datum, Wert und Zahlung seit dem
vorigen Stand. Die Rendite ist zeitgewichtet: Je Abschnitt zählt der Wert vor der Zahlung gegen den
vorigen Wert, die Abschnitte werden multipliziert. Eine Zahlung gilt am Tag ihres Eintrags als
geflossen. Zum Vergleich dient die Basis, die damals galt; spätere Gewichte gehen nie ein.
"""

from __future__ import annotations

import itertools
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from navigator.paths import write_atomic

NEAR = pd.Timedelta(days=10)
"""So nah muss ein Eintrag an einem Monatsende liegen, damit er mit der Basis verglichen wird."""


class TrackError(ValueError):
    """Verständliche Meldung zu einem nicht lesbaren Verlauf."""


@dataclass(frozen=True)
class Entry:
    """Wert des angelegten Vermögens (ohne Notreserve) an einem Tag."""

    day: str  # JJJJ-MM-TT
    value: float  # nach der Zahlung
    currency: str
    flow: float  # Ein- (positiv) oder Auszahlung seit dem vorigen Eintrag
    basis: dict[str, float]  # damals gültige Basisgewichte


def read_track(path: Path) -> list[Entry]:
    """Alle Einträge, ältester zuerst; leer ohne Datei."""
    if not path.exists():
        return []
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
        out = [
            Entry(
                str(pd.Timestamp(r["day"]).date()),
                float(r["value"]),
                str(r["currency"]),
                float(r["flow"]),
                {str(k): float(v) for k, v in r["basis"].items()},
            )
            for r in rows
        ]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise TrackError(
            f"Der Verlauf ({path.name}) ist beschädigt. Portfolio und Aufträge sind nicht "
            "betroffen."
        ) from exc
    if any(not np.isfinite(e.value) or e.value <= 0 or not np.isfinite(e.flow) for e in out):
        raise TrackError(f"Der Verlauf ({path.name}) enthält ungültige Werte.")
    return sorted(out, key=lambda e: e.day)


def _write(path: Path, entries: list[Entry]) -> None:
    text = json.dumps([asdict(e) for e in entries], ensure_ascii=False, indent=1)
    write_atomic(path, text)


def record(
    path: Path,
    day: pd.Timestamp,
    value: float,
    currency: str,
    flow: float = 0.0,
    basis: Mapping[str, float] | None = None,
) -> None:
    """Ergänzt einen Stand. Am selben Tag ersetzt er den vorigen; Zahlungen addieren sich.

    Eine beschädigte Datei bleibt als Sicherung liegen, der Verlauf beginnt dann neu.
    """
    try:
        known = read_track(path)
    except TrackError:
        path.replace(path.with_suffix(".defekt.json"))
        known = []
    today = str(day.date())
    others = [e for e in known if e.day != today]
    paid = flow + sum(e.flow for e in known if e.day == today and e.currency == currency)
    entry = Entry(today, float(value), currency, paid if others else 0.0, dict(basis or {}))
    _write(path, [*others, entry])


def drop_last(path: Path) -> None:
    """Entfernt den jüngsten Eintrag, zum Beispiel nach einem Tippfehler."""
    entries = read_track(path)
    if entries:
        _write(path, entries[:-1])


@dataclass(frozen=True)
class Result:
    """Eigenes Ergebnis seit dem ersten Eintrag in der heutigen Währung."""

    start: pd.Timestamp
    end: pd.Timestamp
    first_value: float
    value: float
    flows: float  # Summe der Ein- und Auszahlungen nach dem ersten Eintrag
    index: pd.Series  # Wert von 1 am Anfang, ohne Zahlungen

    @property
    def gain(self) -> float:
        """Gewinn oder Verlust in Geld."""
        return self.value - self.first_value - self.flows

    @property
    def total(self) -> float:
        """Zeitgewichtete Rendite im ganzen Zeitraum."""
        return float(self.index.iloc[-1] - 1.0)

    @property
    def annual(self) -> float:
        """Rendite pro Jahr; ``nan`` bei weniger als einem Jahr."""
        years = (self.end - self.start).days / 365.25
        return float((1.0 + self.total) ** (1.0 / years) - 1.0) if years >= 1.0 else float("nan")


def own_result(entries: list[Entry], currency: str) -> Result | None:
    """Rendite über alle zusammenhängenden Einträge in ``currency``; ``None`` unter zwei."""
    part: list[Entry] = []
    for entry in reversed(entries):  # nach einem Währungswechsel beginnt der Verlauf neu
        if entry.currency != currency:
            break
        part.insert(0, entry)
    if len(part) < 2:
        return None
    level, levels = 1.0, [1.0]
    for before, now in itertools.pairwise(part):
        level *= max(0.0, now.value - now.flow) / before.value
        levels.append(level)
    days = pd.DatetimeIndex([pd.Timestamp(e.day) for e in part])
    return Result(
        days[0],
        days[-1],
        part[0].value,
        part[-1].value,
        float(sum(e.flow for e in part[1:])),
        pd.Series(levels, index=days),
    )


@dataclass(frozen=True)
class Comparison:
    """Eigene Rendite und Rendite der Basis zwischen denselben Monatsenden."""

    start: pd.Timestamp
    end: pd.Timestamp
    own: float
    basis: float


def compare_with_basis(
    entries: list[Entry], result: Result, returns: pd.DataFrame
) -> Comparison | None:
    """Vergleich über volle Monate; nur Einträge nahe an einem Monatsende zählen als Rand.

    Je Monat gelten die Basisgewichte, die an seinem Anfang gespeichert waren.
    """
    ends = pd.DatetimeIndex(returns.index)
    near: dict[pd.Timestamp, float] = {}
    for day, level in result.index.items():
        gaps = np.abs((ends - pd.Timestamp(str(day))).days.to_numpy())
        if len(gaps) and gaps.min() <= NEAR.days:
            near[ends[int(gaps.argmin())]] = float(level)
    if len(near) < 2:
        return None
    first, last = min(near), max(near)
    known = [(pd.Timestamp(e.day), e.basis) for e in entries if e.basis]
    wealth = 1.0
    for month in ends[(ends > first) & (ends <= last)]:
        begin = month - pd.offsets.MonthEnd(1)
        usable = [b for d, b in known if d <= begin + NEAR]
        if not usable:
            return None
        weights = pd.Series(usable[-1])
        row = returns.loc[month].reindex(weights.index)
        have = weights[row.notna()]
        if have.sum() < 0.9 * weights.sum():
            return None
        wealth *= 1.0 + float((row[have.index] * have).sum() / have.sum())
    return Comparison(first, last, near[last] / near[first] - 1.0, wealth - 1.0)
