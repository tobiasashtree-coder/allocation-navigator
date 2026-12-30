"""Mehrere Mandate oder Depots in einer Anwendung (E-192).

Jedes Mandat hat eigene Einstellungen, ein eigenes Portfolio und eigene Berichte im Ordner
``mandate/<Kennung>``. Kurse und Konjunkturdaten teilen sich alle. Ohne weitere Mandate liegt alles
wie bisher im Datenordner. Die Datei ``mandate.json`` merkt sich Namen und Auswahl.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from navigator.paths import MANDATE_FOLDER, MANDATE_ID, ProjectPaths, write_atomic

MAIN_NAME = "Hauptdepot"
MAX_NAME = 40


class MandateError(ValueError):
    """Verständliche Meldung zu einem nicht möglichen Mandat."""


def _file(paths: ProjectPaths) -> Path:
    return paths.root / f"{MANDATE_FOLDER}{'_demo' if paths.demo else ''}.json"


def _read(paths: ProjectPaths) -> tuple[str, dict[str, str]]:
    """Aktives Mandat und Namen; eine beschädigte Datei gilt als „nur Hauptdepot“."""
    try:
        data = json.loads(_file(paths).read_text(encoding="utf-8"))
        names = {
            str(k): str(v) for k, v in data["namen"].items() if re.fullmatch(MANDATE_ID, str(k))
        }
        active = str(data["aktiv"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "", _found(paths)
    return (active if active in names else ""), names


def _found(paths: ProjectPaths) -> dict[str, str]:
    """Vorhandene Ordner, falls die Namensliste fehlt: Kein Mandat geht unbemerkt verloren."""
    folder = paths.root / MANDATE_FOLDER
    if not folder.exists():
        return {}
    ids = sorted(
        p.name
        for p in folder.iterdir()
        if re.fullmatch(MANDATE_ID, p.name) and replace(paths, mandate=p.name).reports.exists()
    )
    return {k: f"Mandat {k[1:]}" for k in ids}


def _write(paths: ProjectPaths, active: str, names: dict[str, str]) -> None:
    write_atomic(
        _file(paths), json.dumps({"aktiv": active, "namen": names}, ensure_ascii=False, indent=1)
    )


def mandates(paths: ProjectPaths) -> dict[str, str]:
    """Alle Mandate mit Namen; das Hauptdepot hat die leere Kennung."""
    return {"": MAIN_NAME} | _read(paths)[1]


def with_active(paths: ProjectPaths) -> ProjectPaths:
    """Pfade des zuletzt gewählten Mandats."""
    return replace(paths, mandate=_read(paths)[0])


def active_name(paths: ProjectPaths) -> str:
    """Name des Mandats für Berichte; leer, solange es nur das Hauptdepot gibt."""
    known = mandates(paths)
    return known.get(paths.mandate, "") if len(known) > 1 else ""


def select(paths: ProjectPaths, mandate: str) -> None:
    """Wechselt das Mandat."""
    names = _read(paths)[1]
    if mandate and mandate not in names:
        raise MandateError("Dieses Mandat gibt es nicht mehr.")
    _write(paths, mandate, names)


def create(paths: ProjectPaths, name: str) -> str:
    """Legt ein Mandat an und wählt es aus.

    Es übernimmt die gerechneten Ergebnisse und die Art der Nutzung (privat oder gewerblich) des
    aktuellen Mandats. Profil, Umsetzung, Makro-Einfluss und Portfolio sind neu zu wählen.
    """
    from navigator.settings import read_commercial, save_commercial

    title = " ".join(name.split())
    known = _read(paths)[1]
    if not title or len(title) > MAX_NAME:
        raise MandateError(f"Bitte einen Namen mit höchstens {MAX_NAME} Zeichen eingeben.")
    if title.casefold() in {n.casefold() for n in (MAIN_NAME, *known.values())}:
        raise MandateError(f"„{title}“ gibt es schon.")
    folder = paths.root / MANDATE_FOLDER  # auch Ordner des Demo-Modus nie wiederverwenden
    present = {p.name for p in folder.iterdir()} if folder.exists() else set()
    used = {int(k[1:]) for k in {*known, *present} if re.fullmatch(MANDATE_ID, k)}
    mandate = f"m{max(used, default=0) + 1}"
    new = replace(paths, mandate=mandate)
    new.reports.mkdir(parents=True, exist_ok=True)
    if paths.reports.exists():
        shutil.copytree(
            paths.reports,
            new.reports,
            ignore=shutil.ignore_patterns("monthly", "monthly_latest.*", "archive", "*.tmp"),
            dirs_exist_ok=True,
        )
    if read_commercial(paths):
        save_commercial(new, True)
    _write(paths, mandate, known | {mandate: title})
    return mandate


def delete(paths: ProjectPaths) -> Path:
    """Entfernt das aktive Mandat aus der Liste; seine Dateien bleiben umbenannt erhalten."""
    active, names = _read(paths)
    if not active:
        raise MandateError("Das Hauptdepot lässt sich nicht entfernen.")
    old = paths.root / MANDATE_FOLDER / active
    new = old.with_name(f"entfernt_{active}_{datetime.now():%Y%m%d_%H%M%S}")
    if old.exists():
        old.rename(new)
    _write(paths, "", {k: n for k, n in names.items() if k != active})
    return new


def rename(paths: ProjectPaths, name: str) -> None:
    """Benennt das aktive Mandat um."""
    active, names = _read(paths)
    title = " ".join(name.split())
    if not active:
        raise MandateError("Das Hauptdepot behält seinen Namen.")
    if not title or len(title) > MAX_NAME:
        raise MandateError(f"Bitte einen Namen mit höchstens {MAX_NAME} Zeichen eingeben.")
    others = {n.casefold() for k, n in names.items() if k != active} | {MAIN_NAME.casefold()}
    if title.casefold() in others:
        raise MandateError(f"„{title}“ gibt es schon.")
    _write(paths, active, names | {active: title})
