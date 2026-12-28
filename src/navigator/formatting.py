"""Einheitliche deutsche Zahlenformate für Berichte, Kommandozeile und Dashboard."""

from __future__ import annotations

import math


def de(value: float | None, digits: int = 1, sign: bool = False) -> str:
    """Zahl mit Dezimalkomma; fehlende Werte als „–“, nie „−0,0“."""
    if value is None or math.isnan(float(value)):
        return "–"
    rounded = round(float(value), digits) + 0.0
    text = f"{rounded:+.{digits}f}" if sign and rounded != 0 else f"{rounded:.{digits}f}"
    return text.replace(".", ",").replace("-", "−")


def pct(value: float | None, digits: int = 1, sign: bool = False) -> str:
    """Anteil (0,123) als Prozentzahl mit Einheit („12,3 %“)."""
    if value is None or math.isnan(float(value)):
        return "–"
    return f"{de(float(value) * 100, digits, sign)} %"


def pp(value: float | None, digits: int = 1) -> str:
    """Gewichtsdifferenz (0,012) in Prozentpunkten („+1,2 Pp.“)."""
    if value is None or math.isnan(float(value)):
        return "–"
    return f"{de(float(value) * 100, digits, True)} Pp."
