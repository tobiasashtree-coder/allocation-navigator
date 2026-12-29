"""Eigene Kursdateien des Nutzers, zum Beispiel aus einem lizenzierten Datendienst (E-134).

Je Anlageklasse eine Datei ``data/static/eigene/<Klasse>.csv`` mit zwei Spalten: Datum und
Gesamtertragsindex (Ausschüttungen eingerechnet). Die Überschrift der zweiten Spalte ist die
Währung, zum Beispiel ``Datum;EUR``. Monatswerte genügen. Eine eigene Datei hat Vorrang vor allen
Quellen aus dem Netz; für die Zeit davor gelten weiter die bisherigen Reihen.

Statt einzelner Dateien genügt auch eine gemeinsame ``alle.csv`` mit einer Spalte je Klasse;
die Überschrift nennt Klasse und Währung (``Datum;equity_us EUR;gold USD``). Leere Zellen sind
erlaubt. Eine Einzeldatei hat Vorrang vor der gemeinsamen.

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
ALL_FILE = "alle.csv"
MONTHS_NEEDED = 61
"""Monatswerte für 60 Monatsrenditen: so viel braucht die laufende Empfehlung."""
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


def _rows(path: Path) -> list[list[str]]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    head = text.splitlines()[0] if text.strip() else ""
    return list(csv.reader(io.StringIO(text), delimiter=";" if ";" in head else ","))


def _column(path: Path, name: str) -> list[list[str]] | None:
    """Spalte einer Klasse aus der gemeinsamen Datei, im Aufbau einer Einzeldatei."""
    rows = _rows(path)
    for index, cell in enumerate(rows[0] if rows else []):
        words = cell.split()
        if index and words and words[0].casefold() == name:
            if len(words) != 2:
                raise OwnFileError(
                    f"{path.name}: Die Überschrift „{cell.strip()}“ braucht Klasse und Währung, "
                    "zum "
                    f"Beispiel „{name} EUR“"
                )
            picked = [r for r in rows[1:] if len(r) > index and r[index].strip()]
            return [["Datum", words[1]], *([r[0], r[index]] for r in picked)] if picked else None
    return None


def missing_own(config: AppConfig, folder: Path) -> list[str]:
    """Dateien, die ohne private Quellen noch fehlen; ausgeschlossene Klassen brauchen keine."""
    names = [n for n in own_names(config) if n not in config.base.exclude]
    return [n for n in names if read_own(folder, n) is None]


def own_or_excluded(config: AppConfig, folder: Path) -> set[str]:
    """Klassen mit eigenen Kursen und ausgeschlossene Klassen."""
    names = [n for n in own_names(config) if n != US_EQUITY]
    return {n for n in names if n in config.base.exclude or read_own(folder, n) is not None}


def template(config: AppConfig, last: pd.Timestamp) -> str:
    """Vorlage der gemeinsamen Datei: Überschriften und Monatsenden, Werte leer."""
    names = [n for n in own_names(config) if n != US_EQUITY and n not in config.base.exclude]
    head = ";".join(["Datum", *(f"{n} {config.currency.base}" for n in names)])
    days = pd.date_range(end=last, periods=MONTHS_NEEDED, freq="ME")
    return "\n".join([head, *(f"{d:%d.%m.%Y}" + ";" * len(names) for d in days)]) + "\n"


def read_own(folder: Path, name: str) -> tuple[pd.Series, str] | None:
    """Kursreihe und Währung; ``None`` ohne Datei, ``OwnFileError`` bei unbrauchbarem Inhalt."""
    from navigator.allocation.portfolio import parse_number

    path = own_file(folder, name)
    if path is not None:
        rows = _rows(path)
    else:
        path = folder / FOLDER / ALL_FILE
        found = _column(path, name) if path.exists() else None
        if found is None:
            return None
        rows = found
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
