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
import re
import tempfile
from datetime import datetime
from pathlib import Path
from zipfile import BadZipFile

import pandas as pd

from navigator.config import AppConfig
from navigator.data.validate import BLOCKING_MOVE, BLOCKING_MOVE_BITCOIN
from navigator.formatting import pct
from navigator.runlog import utc_now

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
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:  # deutsches Excel speichert CSV-Dateien im Windows-Zeichensatz
        text = data.decode("cp1252", errors="replace")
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


def _heading(cell: str) -> tuple[str, str]:
    """Überschrift in Bezeichnung und Währung zerlegt: „Gold EUR“, „Gold (EUR)“, „Gold, EUR“."""
    codes = "|".join(CURRENCIES)
    found = re.fullmatch(rf"(.*?)[\s,/_-]*[(\[]?\s*({codes})\s*[)\]]?", cell.strip(), re.IGNORECASE)
    return (found[1].strip(), found[2].upper()) if found else (cell.strip(), "")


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
    matching = [
        (index, cell)
        for index, cell in enumerate(rows[0])
        if index
        and cell.strip()
        and name in (known.get(_heading(cell)[0].casefold()), known.get(cell.strip().casefold()))
    ]
    if len(matching) > 1:
        shown = " und ".join(f"„{cell.strip()}“" for _, cell in matching)
        raise OwnFileError(
            f"{path.name}: Zwei Spalten für dieselbe Klasse ({shown}). Bitte eine löschen."
        )
    for index, cell in matching:
        code = _heading(cell)[1]
        if not code:
            raise OwnFileError(
                f"{path.name}: Die Überschrift „{cell.strip()}“ braucht Klasse und Währung, zum "
                f"Beispiel „{name} EUR“"
            )
        picked = [r for r in rows[1:] if len(r) > index and r[index].strip()]
        return [["Datum", code], *([r[0], r[index]] for r in picked)] if picked else None
    return None


def skipped_labels(path: Path, known: set[str]) -> list[str]:
    """Bezeichnungen in der Datei, zu denen es keine Klasse gibt."""
    rows = _rows(path)
    if not rows:
        return []
    if long := _long_columns(rows[0]):
        labels = [r[long[1]].strip() for r in rows[1:] if len(r) > max(long)]
        return list(dict.fromkeys(x for x in labels if x and x.casefold() not in known))
    return [
        c.strip()
        for c in rows[0][1:]
        if c.strip() and not {c.strip().casefold(), _heading(c)[0].casefold()} & known
    ]


def series_notes(name: str, prices: pd.Series, today: pd.Timestamp) -> list[str]:
    """Auffälligkeiten einer eigenen Reihe; Werte in der Zukunft sind ein Fehler."""
    if prices.index[-1] > today:
        raise OwnFileError(f"{name}: Der Kurs vom {prices.index[-1]:%d.%m.%Y} liegt in der Zukunft")
    if name == US_EQUITY:
        return []
    monthly = prices.groupby(prices.index.to_period("M")).last()
    notes = []
    wanted = pd.period_range(monthly.index[0], monthly.index[-1], freq="M")
    recent = wanted[-MONTHS_NEEDED:]
    if gaps := [str(m) for m in recent if m not in monthly.index]:
        notes.append(f"{name}: Es fehlen Monate ({', '.join(gaps[:4])}{' …' * (len(gaps) > 4)})")
    finished = (today - pd.offsets.MonthEnd(1)).to_period("M")
    if monthly.index[-1] < finished:
        notes.append(
            f"{name}: Der letzte Kurs ist vom {prices.index[-1]:%d.%m.%Y}; für eine aktuelle "
            f"Empfehlung fehlt der Stand Ende {finished.strftime('%m/%Y')}"
        )
    if len(monthly) < MONTHS_NEEDED:
        notes.append(
            f"{name}: nur {len(monthly)} Monatswerte; für die Zeit davor gelten die bisherigen "
            f"Quellen, ohne sie braucht die Empfehlung {MONTHS_NEEDED}"
        )
    moves = monthly.pct_change().dropna().iloc[-(MONTHS_NEEDED - 1) :]
    limit = BLOCKING_MOVE_BITCOIN if name == "bitcoin" else BLOCKING_MOVE
    for month, value in moves[moves.abs() > limit].items():
        notes.append(
            f"{name}: {pct(float(value), 0, True)} im Monat {month}. Stimmt der Kurs? Ohne deine "
            "Bestätigung rechnet das Tool damit nicht"
        )
    return notes


def _known_series(folder: Path, known: dict[str, str], config: AppConfig) -> list[str]:
    """Klassen der bisherigen gemeinsamen Datei; Einzeldateien bleiben und zählen nicht."""
    out = []
    for name in own_names(config):
        try:
            if own_file(folder, name) is None and read_own(folder, name, known) is not None:
                out.append(name)
        except OwnFileError:
            continue
    return out


def save_upload(
    config: AppConfig, folder: Path, name: str, content: bytes
) -> tuple[list[str], list[str]]:
    """Prüft eine gemeinsame Datei und legt sie ab; liefert gefundene Klassen und Hinweise.

    Erst wenn alle Spalten lesbar sind, ersetzt sie die bisherige.
    """
    target = "alle.xlsx" if name.lower().endswith(".xlsx") else "alle.csv"
    own = folder / FOLDER
    own.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        trial = Path(temp) / FOLDER
        trial.mkdir()
        (trial / target).write_bytes(content)
        known = aliases(config)
        series = {n: read_own(Path(temp), n, known) for n in own_names(config)}
        found = [n for n, item in series.items() if item is not None]
        today = pd.Timestamp(utc_now().date())
        notes = [x for n, item in series.items() if item for x in series_notes(n, item[0], today)]
        unknown = skipped_labels(trial / target, {*known, US_EQUITY})
        if unknown:
            shown = ", ".join(f"„{x}“" for x in unknown[:8]) + (" …" if len(unknown) > 8 else "")
            notes.insert(0, f"Übersprungen, weil unbekannt: {shown}")
    if not found:
        raise OwnFileError(
            (f"{notes[0]}. " if unknown else "")
            + "In der Datei steht keine bekannte Klasse. Überschriften sind Kürzel, Klassennamen "
            "oder "
            "die ISIN der Beispielfonds, zusammen mit der Währung."
        )
    lost = [n for n in _known_series(folder, known, config) if n not in found]
    if lost:
        shown = ", ".join(lost[:8]) + (" …" if len(lost) > 8 else "")
        notes.insert(0, f"Ersetzt die bisherige Datei; diese Klassen entfallen: {shown}")
    for old in ALL_FILES:
        (own / old).unlink(missing_ok=True)
    (own / target).write_bytes(content)
    return found, notes


def save_daily(config: AppConfig, folder: Path, content: bytes) -> str:
    """Prüft die Tageswerte des S&P 500 und legt sie ab; liefert eine Bestätigung (E-203)."""
    known = aliases(config)
    with tempfile.TemporaryDirectory() as temp:
        trial = Path(temp) / FOLDER
        trial.mkdir()
        (trial / f"{US_EQUITY}.csv").write_bytes(content)
        item = read_own(Path(temp), US_EQUITY, known)
    if item is None:
        raise OwnFileError("Die Datei enthält keine Werte.")
    days = pd.DatetimeIndex(item[0].index)
    per_month = len(days) / max(1, len(days.to_period("M").unique()))
    if per_month < 15:
        raise OwnFileError(
            f"Gebraucht werden Tageswerte; die Datei enthält im Schnitt {per_month:.0f} je Monat."
        )
    own = folder / FOLDER
    own.mkdir(parents=True, exist_ok=True)
    (own / f"{US_EQUITY}.csv").write_bytes(content)
    return f"Übernommen: {len(days)} Tageswerte bis {days[-1]:%d.%m.%Y}."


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


def parse_day(text: str) -> pd.Timestamp:
    """Datum in deutscher oder internationaler Schreibweise, auch mit Uhrzeit.

    Schrägstriche gelten nur, wenn die Reihenfolge eindeutig ist (Tag über 12); sonst könnten Tag
    und Monat unbemerkt vertauscht werden.
    """
    cell = re.split(r"[ T]", text.strip())[0]
    if found := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", cell):
        first, second = int(found[1]), int(found[2])
        if first > 12 >= second:
            return pd.Timestamp(int(found[3]), second, first)
        if second > 12 >= first:
            return pd.Timestamp(int(found[3]), first, second)
        raise ValueError(f"mehrdeutiges Datum: {text}")
    if re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{2}", cell):
        return pd.Timestamp(pd.to_datetime(cell, format="%d.%m.%y"))
    if not cell:
        raise ValueError("leeres Datum")
    return pd.Timestamp(pd.to_datetime(cell, format="%d.%m.%Y" if "." in cell else "%Y-%m-%d"))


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
            day = parse_day(row[0])
        except ValueError as exc:
            raise OwnFileError(
                f"{path.name}, Zeile {number}: „{row[0].strip()}“ ist kein lesbares Datum. "
                "Erwartet wird Tag.Monat.Jahr, zum Beispiel 30.11.2026, oder 2026-11-30."
            ) from exc
        try:
            value = parse_number(row[1])
        except (ValueError, IndexError) as exc:
            shown = row[1].strip() if len(row) > 1 else ""
            raise OwnFileError(
                f"{path.name}, Zeile {number}: „{shown}“ ist kein lesbarer Kurs. Erwartet wird "
                "eine Zahl, zum Beispiel 101,25."
            ) from exc
        if value <= 0:
            raise OwnFileError(f"{path.name}, Zeile {number}: Kurse müssen über null liegen")
        values[day] = value
    if len(values) < 2:
        raise OwnFileError(f"{path.name}: zu wenige Werte")
    return pd.Series(values, name=name).sort_index(), currency
