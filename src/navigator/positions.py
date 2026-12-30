"""Einzelne Positionen des Depots mit dauerhafter Zuordnung zur Anlageklasse (E-219).

Wer mehrere Fonds je Klasse hält, trägt sie einzeln ein oder liest die Datei seiner Bank ein. Das
Programm addiert je Klasse und merkt sich die Zuordnung in ``positionen.csv``. Ein Mischfonds steht
in mehreren Zeilen, je Klasse mit seinem Teilbetrag. Gerechnet wird weiter mit den Summen.
"""

from __future__ import annotations

import csv
import re
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

import pandas as pd

from navigator.allocation.base import WORLD, WORLD_NAME, world_members
from navigator.allocation.portfolio import (
    RESERVE,
    RESERVE_NAME,
    asset_key,
    example_isins,
    parse_number,
)
from navigator.config import AppConfig
from navigator.data.own import OwnFileError, _rows
from navigator.paths import write_atomic

HEADER = ["Name", "ISIN", "Klasse", "Wert"]
ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")
NAMES = {
    "name": (
        "name",
        "bezeichnung",
        "wertpapier",
        "wertpapiername",
        "wertpapierbezeichnung",
        "produkt",
        "titel",
        "instrument",
        "fonds",
        "position",
    ),
    "isin": ("isin",),
    "value": (
        "kurswert",
        "marktwert",
        "gesamtwert",
        "aktueller wert",
        "wert",
        "betrag",
        "market value",
        "value",
    ),
    "currency": ("währung", "waehrung", "currency", "whg", "whg."),
}
"""Übliche Überschriften in Depotauszügen; Zusätze wie „in EUR“ sind erlaubt."""


OPEN = "bitte wählen"
"""Anzeige, solange die Klasse fehlt."""


class PositionsError(ValueError):
    """Verständliche Meldung zu einer nicht lesbaren Positionsliste."""


@dataclass(frozen=True)
class Position:
    """Ein Fonds oder Wertpapier; ``asset`` ist leer, solange die Zuordnung fehlt."""

    name: str
    isin: str
    asset: str
    value: float


def class_names(config: AppConfig) -> dict[str, str]:
    """Wählbare Klassen mit Bezeichnung, samt Weltfonds und Notreserve."""
    names = {k: a.name for k, a in config.universe.enabled_assets().items()}
    return {WORLD: WORLD_NAME} | names | {RESERVE: RESERVE_NAME}


def read_positions(path: Path, config: AppConfig) -> list[Position]:
    """Gespeicherte Positionen; leer ohne Datei."""
    if not path.exists():
        return []
    try:
        rows = list(csv.reader(path.read_text("utf-8-sig").splitlines(), delimiter=";"))
        if rows[0] != HEADER:
            raise ValueError("Kopfzeile")
        return [
            Position(r[0], r[1], asset_key(r[2], config) or "", parse_number(r[3]))
            for r in rows[1:]
        ]
    except (OSError, ValueError, IndexError) as exc:
        raise PositionsError(
            f"{path.name} ist beschädigt. Deine Beträge je Klasse sind nicht betroffen."
        ) from exc


def write_positions(path: Path, positions: list[Position], config: AppConfig) -> None:
    """Speichert die Positionen so, dass deutsches Excel sie direkt öffnet."""
    names = class_names(config)
    rows = [HEADER]
    for p in positions:
        value = f"{p.value:.2f}".replace(".", ",")
        rows.append([_clean(p.name), p.isin, names.get(p.asset, ""), value])
    text = "\n".join(";".join(r) for r in rows) + "\n"
    write_atomic(path, "\ufeff" + text)


def _clean(text: str) -> str:
    """Name ohne Zeichen, die die Datei zerlegen oder in Excel als Formel gelten."""
    return re.sub(r"[;\"\r\n]+", " ", text).strip().lstrip("=+@-").strip()


def totals(positions: list[Position]) -> dict[str, float]:
    """Summe je Klasse."""
    out: dict[str, float] = {}
    for p in positions:
        if p.asset:
            out[p.asset] = out.get(p.asset, 0.0) + p.value
    return out


def _order_key(asset: str, config: AppConfig) -> str:
    """Zeile der Auftragsliste: Bei „Kompakt“ gehören alle Aktienregionen zum Weltfonds."""
    return WORLD if asset in world_members(config) else asset


def follow(
    positions: list[Position], values: Mapping[str, float], config: AppConfig
) -> list[Position]:
    """Passt die Positionen an neue Summen je Klasse an, zum Beispiel nach ausgeführten Aufträgen.

    Innerhalb einer Klasse ändern sich alle Positionen im gleichen Verhältnis. Eine neue Klasse
    beginnt mit dem Beispielfonds. Positionen ohne Wert bleiben, damit die Zuordnung nicht verloren
    geht.
    """
    names, isins = class_names(config), example_isins(config)
    old: dict[str, float] = {}
    new: dict[str, float] = {}
    for p in positions:
        key = _order_key(p.asset, config)
        old[key] = old.get(key, 0.0) + p.value
    for asset, value in values.items():
        key = _order_key(asset, config)
        new[key] = new.get(key, 0.0) + float(value)
    out = []
    for p in positions:
        key = _order_key(p.asset, config)
        share = p.value / old[key] if old.get(key, 0.0) > 0 else 0.0
        out.append(replace(p, value=round(new.get(key, 0.0) * share, 2)))
    for asset, value in new.items():
        if value > 0.005 and old.get(asset, 0.0) <= 0 and asset in names:
            first = next(
                (i for i, p in enumerate(out) if _order_key(p.asset, config) == asset), None
            )
            if first is not None:
                out[first] = replace(out[first], value=round(float(value), 2))
            else:
                name = names[asset].split(" (")[0]
                out.append(Position(name, isins.get(asset, ""), asset, round(float(value), 2)))
    return out


def own_funds(positions: list[Position], config: AppConfig) -> dict[str, str]:
    """Je Zeile der Auftragsliste die eigenen Positionen in Worten, die größte zuerst."""
    out: dict[str, str] = {}
    for asset in {_order_key(p.asset, config) for p in positions if p.asset and p.value > 0}:
        same = [p for p in positions if _order_key(p.asset, config) == asset and p.value > 0]
        held = sorted(same, key=lambda p: -p.value)
        shown = held[0].name + (f", {held[0].isin}" if held[0].isin else "")
        if len(held) > 1:
            shown += f" und {len(held) - 1} weitere"
        out[asset] = shown
    return out


def name_own_funds(table: pd.DataFrame, positions: list[Position], config: AppConfig) -> None:
    """Nennt in einer Auftragsliste den eigenen Fonds statt des Beispiels."""
    for asset, text in own_funds(positions, config).items():
        if asset in table.index:
            table.loc[asset, "ISIN"] = text


def _find(cells: list[str], wanted: tuple[str, ...]) -> int | None:
    """Spalte zu einer Bezeichnung; Reihenfolge in ``wanted`` ist der Vorrang."""
    plain = [re.sub(r"\s*(\(.*\)|in\s+\S+)$", "", c.strip().casefold()).strip() for c in cells]
    return next((plain.index(w) for w in wanted if w in plain), None)


def read_depot(
    name: str, content: bytes, known: list[Position], config: AppConfig
) -> tuple[list[Position], list[str]]:
    """Liest einen Depotauszug (CSV oder Excel) und ordnet bekannte ISIN ihrer Klasse zu.

    Bekannt sind frühere Zuordnungen und die Beispielfonds. War eine ISIN bisher auf mehrere Klassen
    verteilt (Mischfonds), wird der neue Wert im gleichen Verhältnis verteilt. Dazu Hinweise.
    """
    suffix = ".xlsx" if name.lower().endswith(".xlsx") else ".csv"
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / f"depot{suffix}"
        path.write_bytes(content)
        try:
            rows = _rows(path)
            if suffix == ".csv" and max((len(r) for r in rows), default=0) < 3:
                rows = _guess(content)
        except (OwnFileError, csv.Error) as exc:
            raise PositionsError(
                "Die Datei ist nicht lesbar. Bitte als CSV oder Excel speichern."
            ) from exc
    head = None
    for i, row in enumerate(rows[:40]):  # Bankdateien beginnen oft mit Kontoangaben
        value, isin, label = (_find(row, NAMES[k]) for k in ("value", "isin", "name"))
        if value is not None and (isin is not None or label is not None):
            head = (i, value, isin, label, _find(row, NAMES["currency"]))
            break
    if head is None:
        raise PositionsError(
            "Keine passende Kopfzeile gefunden. Gebraucht werden eine Spalte „Wert“ (oder "
            "„Kurswert“, „Marktwert“) und eine Spalte „ISIN“ oder „Name“."
        )
    start, value, isin, label, money = head
    base = config.currency.base
    unit = re.search(r"\b([A-Z]{3})\b", rows[start][value])
    out: list[Position] = []
    notes: list[str] = []
    examples = {v: k for k, v in example_isins(config).items()}
    for row in rows[start + 1 :]:
        cells = [*row, *[""] * (len(rows[start]) - len(row))]
        code = cells[isin].strip().upper() if isin is not None else ""
        code = code if ISIN.fullmatch(code) else ""
        title = _clean(cells[label]) if label is not None else ""
        if not code and (not title or re.match(r"(gesamt|summe|total)\b", title.casefold())):
            continue
        try:
            amount = parse_number(re.sub(r"[^\d.,\-−]", "", cells[value]).replace("−", "-"))
        except ValueError:
            notes.append(f"{title or code}: kein lesbarer Wert, bitte selbst eintragen.")
            amount = 0.0
        currency = cells[money].strip().upper() if money is not None else (unit[1] if unit else "")
        if currency and currency not in (base, "€" if base == "EUR" else base):
            notes.append(f"{title or code}: Betrag in {currency}, bitte in {base} umrechnen.")
        if amount < 0:
            notes.append(f"{title or code}: negativer Wert, bitte prüfen.")
            amount = 0.0
        before = [p for p in known if p.asset and (p.isin == code if code else p.name == title)]
        title = title or (before[0].name if before else code)
        weight = sum(p.value for p in before)
        if len(before) > 1 and weight > 0:
            for p in before:
                part = round(amount * p.value / weight, 2)
                out.append(Position(title, code, p.asset, part))
        else:
            asset = before[0].asset if before else examples.get(code, "")
            out.append(Position(title, code, asset, round(amount, 2)))
    if not out:
        raise PositionsError("In der Datei steht keine Position.")
    return out, notes


def _guess(content: bytes) -> list[list[str]]:
    """Zweiter Versuch: Die erste Zeile verrät das Trennzeichen nicht, die häufigste schon."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")
    delimiter = max((";", "\t", ","), key=text.count)
    return list(csv.reader(text.splitlines(), delimiter=delimiter))


def table(positions: list[Position], config: AppConfig) -> pd.DataFrame:
    """Positionen als Eingabetabelle."""
    names = class_names(config)
    return pd.DataFrame(
        {
            "Name": [p.name for p in positions],
            "ISIN": [p.isin for p in positions],
            "Klasse": [names.get(p.asset, OPEN) for p in positions],
            "Wert": [
                f"{p.value:,.2f}".translate(str.maketrans(",.", ".,")) if p.value else ""
                for p in positions
            ],
        },
        dtype=object,
    )


def from_table(frame: pd.DataFrame, config: AppConfig) -> list[Position]:
    """Geprüfte Positionen aus der Eingabetabelle; leere Zeilen entfallen."""
    out = []
    for number, row in enumerate(frame.to_dict("records"), start=1):
        name, isin, klass, raw = (
            "" if x is None or x != x else str(x).strip()
            for x in (row.get("Name"), row.get("ISIN"), row.get("Klasse"), row.get("Wert"))
        )
        if not (name or isin or raw):
            continue
        shown = name or isin or f"Zeile {number}"
        try:
            value = parse_number(raw)
        except ValueError:
            raise PositionsError(f"{shown}: „{raw}“ ist keine Zahl.") from None
        if not 0 <= value < 1e15:
            raise PositionsError(f"{shown}: „{raw}“ ist kein gültiger Betrag.")
        asset = asset_key(klass, config) if klass else None
        if asset is None:
            raise PositionsError(f"{shown}: Bitte eine Klasse wählen.")
        code = isin.upper()
        if code and not ISIN.fullmatch(code):
            raise PositionsError(f"{shown}: „{isin}“ ist keine ISIN (zwölf Zeichen).")
        out.append(Position(_clean(name) or code or klass, code, asset, value))
    return out
