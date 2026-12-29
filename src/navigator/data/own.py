"""Eigene Kursdateien des Nutzers, zum Beispiel aus einem lizenzierten Datendienst (E-134).

Je Anlageklasse eine Datei ``data/static/eigene/<Klasse>.csv`` mit zwei Spalten: Datum und
Gesamtertragsindex (Ausschüttungen eingerechnet). Die Überschrift der zweiten Spalte ist die
Währung, zum Beispiel ``Datum;EUR``. Monatswerte genügen. Eine eigene Datei hat Vorrang vor allen
Quellen aus dem Netz; für die Zeit davor gelten weiter die bisherigen Reihen.

``us_equity_price.csv`` (S&P 500, Tageswerte, ``Datum;USD``) versorgt die Marktmerkmale der
Methode B. So lassen sich Yahoo Finance und Tiingo in ``config/sources.yaml`` ganz ausschalten.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pandas as pd

from navigator.config import AppConfig

FOLDER = "eigene"
US_EQUITY = "us_equity_price"
CURRENCIES = ("EUR", "USD", "CHF", "GBP", "JPY")


class OwnFileError(ValueError):
    """Eine eigene Kursdatei ist nicht verwendbar."""


def own_names(config: AppConfig) -> list[str]:
    """Mögliche Dateinamen (ohne Endung)."""
    return [a for a in config.universe.enabled_assets() if a != "cash"] + [US_EQUITY]


def own_file(folder: Path, name: str) -> Path | None:
    """Pfad der eigenen Datei, wenn sie existiert."""
    path = folder / FOLDER / f"{name}.csv"
    return path if path.exists() else None


def read_own(folder: Path, name: str) -> tuple[pd.Series, str] | None:
    """Kursreihe und Währung; ``None`` ohne Datei, ``OwnFileError`` bei unbrauchbarem Inhalt."""
    path = own_file(folder, name)
    if path is None:
        return None
    from navigator.allocation.portfolio import parse_number

    text = path.read_text(encoding="utf-8-sig", errors="replace")
    head = text.splitlines()[0] if text.strip() else ""
    rows = list(csv.reader(io.StringIO(text), delimiter=";" if ";" in head else ","))
    if not rows or len(rows[0]) != 2:
        raise OwnFileError(f"{path.name}: erwartet werden zwei Spalten, zum Beispiel „Datum;EUR“")
    currency = rows[0][1].strip().upper()
    if currency not in CURRENCIES:
        raise OwnFileError(
            f"{path.name}: Die Überschrift der zweiten Spalte muss die Währung sein "
            f"({', '.join(CURRENCIES)}), nicht „{rows[0][1].strip()}“"
        )
    values: dict[pd.Timestamp, float] = {}
    for number, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        try:
            cell = row[0].strip()
            day = pd.to_datetime(cell, format="%d.%m.%Y" if "." in cell else "%Y-%m-%d")
            value = parse_number(row[1])
        except (ValueError, IndexError) as exc:
            raise OwnFileError(f"{path.name}, Zeile {number}: nicht lesbar") from exc
        if value <= 0:
            raise OwnFileError(f"{path.name}, Zeile {number}: Kurse müssen über null liegen")
        values[day] = value
    if len(values) < 2:
        raise OwnFileError(f"{path.name}: zu wenige Werte")
    return pd.Series(values, name=name).sort_index(), currency
