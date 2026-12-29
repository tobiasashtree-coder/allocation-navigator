"""Eigene Kursdateien des Nutzers, zum Beispiel aus einem lizenzierten Datendienst (E-134).

Je Anlageklasse eine Datei ``data/static/eigene/<Klasse>.csv`` mit zwei Spalten: Datum und
Gesamtertragsindex (Ausschüttungen eingerechnet). Die Überschrift der zweiten Spalte ist die
Währung, zum Beispiel ``Datum;EUR``. Monatswerte genügen. Eine eigene Datei hat Vorrang vor allen
Quellen aus dem Netz; für die Zeit davor gelten weiter die bisherigen Reihen.

Statt einzelner Dateien genügt auch eine gemeinsame ``alle.csv`` oder ``alle.xlsx`` (E-157), wie sie
Datendienste und Banken üblicherweise exportieren:

- **eine Spalte je Klasse:** Überschrift aus Klasse und Währung (``Datum;equity_us EUR;gold USD``).
  Statt des Kürzels geht der Klassenname oder die ISIN des Beispielfonds.
- **eine Zeile je Kurs:** Spalten für Datum, ISIN oder Klasse, Kurs und Währung.

Leere Zellen sind erlaubt. Eine Einzeldatei hat Vorrang vor der gemeinsamen.

``us_equity_price.csv`` (S&P 500, Tageswerte, ``Datum;USD``) versorgt die Marktmerkmale der
Methode B. So lassen sich Yahoo Finance und Tiingo in ``config/sources.yaml`` ganz ausschalten.
"""

from __future__ import annotations

import csv
import io
import math
import tempfile
from datetime import datetime
from pathlib import Path
from zipfile import BadZipFile

import pandas as pd

from navigator.config import AppConfig

FOLDER = "eigene"
US_EQUITY = "us_equity_price"
ALL_FILES = ("alle.csv", "alle.xlsx")
DATE_NAMES = {"datum", "date", "tag", "stichtag"}
CLASS_NAMES = {"isin", "klasse", "asset", "kürzel", "instrument", "wertpapier"}
PRICE_NAMES = {"kurs", "schlusskurs", "wert", "nav", "price", "close", "indexstand", "preis"}
CURRENCY_NAMES = {"währung", "waehrung", "currency", "whg"}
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
    """Zellen einer CSV- oder Excel-Datei als Text."""
    if path.suffix == ".xlsx":
        try:
            sheet = pd.read_excel(path, header=None, dtype=object)
        except (ValueError, OSError, KeyError, BadZipFile) as exc:
            raise OwnFileError(f"{path.name}: Die Excel-Datei ist nicht lesbar") from exc
        return [[_cell(x) for x in row] for row in sheet.itertuples(index=False)]
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    head = text.splitlines()[0] if text.strip() else ""
    delimiter = max((";", "\t", ","), key=head.count)
    return list(csv.reader(io.StringIO(text), delimiter=delimiter))


def _cell(value: object) -> str:
    if value is None or value is pd.NaT or (isinstance(value, float) and math.isnan(value)):
        return ""
    if isinstance(value, datetime):
        return f"{value:%Y-%m-%d}"
    if isinstance(value, float):  # Komma, damit „1.250“ nicht als Tausender gilt
        return repr(value).replace(".", ",")
    return str(value)


def aliases(config: AppConfig) -> dict[str, str]:
    """Klassenname und ISIN des Beispielfonds je Klasse -> Kürzel (alles klein geschrieben)."""
    out: dict[str, str] = {}
    for key, asset in config.universe.assets.items():
        out |= {key.casefold(): key, asset.name.casefold(): key}
        if asset.example is not None:
            out[asset.example.isin.casefold()] = key
    return out


def _long_columns(head: list[str]) -> tuple[int, int, int, int] | None:
    """Spalten für Datum, Klasse, Kurs und Währung, wenn die Datei eine Zeile je Kurs hat."""
    cells = [c.strip().casefold() for c in head]
    found = []
    for names in (DATE_NAMES, CLASS_NAMES, PRICE_NAMES, CURRENCY_NAMES):
        index = next((i for i, c in enumerate(cells) if c in names), None)
        if index is None:
            return None
        found.append(index)
    return found[0], found[1], found[2], found[3]


def _column(path: Path, name: str, known: dict[str, str]) -> list[list[str]] | None:
    """Kurse einer Klasse aus der gemeinsamen Datei, im Aufbau einer Einzeldatei."""
    rows = _rows(path)
    if not rows:
        return None
    if long := _long_columns(rows[0]):
        day, label, price, currency = long
        picked = [
            r
            for r in rows[1:]
            if len(r) > max(long)
            and known.get(r[label].strip().casefold(), "") == name
            and r[price].strip()
        ]
        if not picked:
            return None
        currencies = {r[currency].strip().upper() for r in picked}
        if len(currencies) != 1:
            raise OwnFileError(f"{path.name}: {name} steht in mehreren Währungen in der Datei")
        return [["Datum", currencies.pop()], *([r[day], r[price]] for r in picked)]
    for index, cell in enumerate(rows[0]):
        words = cell.split()
        if not index or not words:
            continue
        whole = known.get(cell.strip().casefold(), "")
        if whole != name and known.get(" ".join(words[:-1]).casefold(), "") != name:
            continue
        if whole == name:
            raise OwnFileError(
                f"{path.name}: Die Überschrift „{cell.strip()}“ braucht Klasse und Währung, zum "
                f"Beispiel „{name} EUR“"
            )
        picked = [r for r in rows[1:] if len(r) > index and r[index].strip()]
        return [["Datum", words[-1]], *([r[0], r[index]] for r in picked)] if picked else None
    return None


def save_upload(config: AppConfig, folder: Path, name: str, content: bytes) -> list[str]:
    """Prüft eine gemeinsame Datei und legt sie ab; liefert die gefundenen Klassen.

    Erst wenn alle Spalten lesbar sind, ersetzt sie die bisherige.
    """
    target = "alle.xlsx" if name.lower().endswith(".xlsx") else "alle.csv"
    own = folder / FOLDER
    own.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        trial = Path(temp) / FOLDER
        trial.mkdir()
        (trial / target).write_bytes(content)
        found = [
            n for n in own_names(config) if read_own(Path(temp), n, aliases(config)) is not None
        ]
    if not found:
        raise OwnFileError(
            "In der Datei steht keine bekannte Klasse. Überschriften sind Kürzel, Klassennamen "
            "oder "
            "die ISIN der Beispielfonds, zusammen mit der Währung."
        )
    for old in ALL_FILES:
        (own / old).unlink(missing_ok=True)
    (own / target).write_bytes(content)
    return found


def missing_own(config: AppConfig, folder: Path) -> list[str]:
    """Dateien, die ohne private Quellen noch fehlen; ausgeschlossene Klassen brauchen keine."""
    names = [n for n in own_names(config) if n not in config.base.exclude]
    return [n for n in names if read_own(folder, n, aliases(config)) is None]


def own_or_excluded(config: AppConfig, folder: Path) -> set[str]:
    """Klassen mit eigenen Kursen und ausgeschlossene Klassen."""
    names = [n for n in own_names(config) if n != US_EQUITY]
    return {
        n
        for n in names
        if n in config.base.exclude or read_own(folder, n, aliases(config)) is not None
    }


def template(config: AppConfig, last: pd.Timestamp) -> str:
    """Vorlage der gemeinsamen Datei: Überschriften und Monatsenden, Werte leer."""
    names = [n for n in own_names(config) if n != US_EQUITY and n not in config.base.exclude]
    head = ";".join(["Datum", *(f"{n} {config.currency.base}" for n in names)])
    days = pd.date_range(end=last, periods=MONTHS_NEEDED, freq="ME")
    return "\n".join([head, *(f"{d:%d.%m.%Y}" + ";" * len(names) for d in days)]) + "\n"


def read_own(
    folder: Path, name: str, known: dict[str, str] | None = None
) -> tuple[pd.Series, str] | None:
    """Kursreihe und Währung; ``None`` ohne Datei, ``OwnFileError`` bei unbrauchbarem Inhalt."""
    from navigator.allocation.portfolio import parse_number

    path = own_file(folder, name)
    if path is not None:
        rows = _rows(path)
    else:
        shared = [folder / FOLDER / n for n in ALL_FILES if (folder / FOLDER / n).exists()]
        if not shared:
            return None
        path = shared[0]
        found = _column(path, name, known or {name.casefold(): name})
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
