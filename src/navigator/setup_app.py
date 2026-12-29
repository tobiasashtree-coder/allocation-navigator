"""Einrichtung der installierten Anwendung: Datenordner, API-Schlüssel, Übernahme alter Daten.

Die Windows-Anwendung bringt Programm und Konfiguration mit. Daten, Berichte, Portfolio und
Schlüssel liegen getrennt davon im Benutzerordner, damit ein Update sie nie anfasst.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import requests
from dotenv import dotenv_values

APP_NAME = "Allokations-Navigator"
KEYS = ("FRED_API_KEY", "TIINGO_API_KEY")
MANIFEST = ".installiert.json"


class SetupError(ValueError):
    """Verständliche Meldung zu einem Problem bei der Einrichtung."""


def bundle_dir() -> Path:
    """Ordner mit der mitgelieferten Konfiguration (Programmordner oder Projektordner)."""
    packed = getattr(sys, "_MEIPASS", None)
    return Path(packed) if packed else Path(__file__).resolve().parents[2]


def user_home() -> Path:
    """Ordner für Daten und Einstellungen des Nutzers."""
    if custom := os.environ.get("NAVIGATOR_APP_HOME"):
        return Path(custom).expanduser().resolve()
    if local := os.environ.get("LOCALAPPDATA"):
        return Path(local) / APP_NAME
    return Path.home() / ".local" / "share" / "allokations-navigator"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare_home(home: Path, bundle: Path) -> list[str]:
    """Legt den Datenordner an und aktualisiert die Konfiguration; liefert Hinweise.

    Eine vom Nutzer geänderte Datei bleibt erhalten, solange die mitgelieferte Fassung gleich
    bleibt. Bringt ein Update eine neue Fassung, gilt diese; die eigene wird daneben gesichert.
    """
    source, target = bundle / "config", home / "config"
    if not (source / "universe.yaml").exists():
        raise SetupError(f"Die Konfiguration fehlt im Programmordner ({source}).")
    target.mkdir(parents=True, exist_ok=True)
    manifest = target / MANIFEST
    try:
        known: dict[str, str] = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    notes = []
    shipped = {}
    for file in sorted(source.glob("*.yaml")):
        shipped[file.name] = new = _digest(file)
        own = target / file.name
        if own.exists():
            present = _digest(own)
            if present == new or known.get(file.name) == new:
                continue  # aktuell, oder bewusst vom Nutzer geändert
            if present != known.get(file.name):
                backup = own.with_name(f"{own.stem}.eigene-{date.today():%Y-%m-%d}.bak")
                shutil.copyfile(own, backup)
                notes.append(
                    f"{file.name}: Das Update bringt eine neue Fassung. Deine geänderte Datei "
                    f"liegt als {backup.name} daneben."
                )
        shutil.copyfile(file, own)
    manifest.write_text(json.dumps(shipped, indent=1), encoding="utf-8")
    return notes


def restore_config(home: Path, bundle: Path) -> list[str]:
    """Setzt geänderte Konfigurationsdateien auf die mitgelieferte Fassung; eigene als ``.bak``."""
    done = []
    for file in sorted((bundle / "config").glob("*.yaml")):
        own = home / "config" / file.name
        if own.exists() and _digest(own) == _digest(file):
            continue
        if own.exists() and own.resolve() != file.resolve():
            shutil.copyfile(own, own.with_name(f"{own.stem}.eigene-{date.today():%Y-%m-%d}.bak"))
        own.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, own)
        done.append(file.name)
    return done


# --------------------------------------------------------------------- API-Schlüssel
def read_keys(home: Path) -> dict[str, str]:
    """Gespeicherte Schlüssel aus ``.env`` (nur vorhandene)."""
    path = home / ".env"
    values = dotenv_values(path) if path.exists() else {}
    return {k: str(values[k]).strip() for k in KEYS if values.get(k)}


def check_key(name: str, value: str) -> str:
    """Bereinigt einen Schlüssel und prüft die Form; der Wert erscheint nie in Meldungen."""
    text = value.strip().strip("\"'").strip()
    if name == "FRED_API_KEY" and not re.fullmatch(r"[0-9a-z]{32}", text):
        raise SetupError(
            "Der FRED-Schlüssel besteht aus genau 32 Kleinbuchstaben und Ziffern. "
            "Bitte noch einmal vollständig kopieren."
        )
    if not re.fullmatch(r"[0-9A-Za-z_-]{16,128}", text):
        raise SetupError("Der Tiingo-Schlüssel enthält unzulässige Zeichen oder ist zu kurz.")
    return text


def test_fred_key(key: str) -> bool:
    """Probeabruf bei FRED; ``SetupError`` nur, wenn FRED den Schlüssel ausdrücklich ablehnt.

    Ohne Verbindung gilt der Schlüssel als ungeprüft und wird trotzdem gespeichert. Der Wert
    erscheint in keiner Meldung und in keinem Protokoll.
    """
    try:
        reply = requests.get(
            "https://api.stlouisfed.org/fred/series",
            params={"series_id": "GDP", "api_key": key, "file_type": "json"},
            timeout=8,
        )
    except requests.RequestException:
        return False
    if reply.status_code == 400 and "api_key" in reply.text:
        raise SetupError(
            "FRED kennt diesen Schlüssel nicht. Bitte auf der FRED-Seite noch einmal kopieren; ein "
            "neuer Schlüssel ist sofort gültig."
        )
    return reply.status_code == 200


test_fred_key.__test__ = False  # type: ignore[attr-defined]  # kein pytest-Test


def save_keys(home: Path, values: dict[str, str]) -> None:
    """Speichert Schlüssel in ``.env``; leere Eingaben lassen den alten Wert stehen."""
    clean = {k: check_key(k, v) for k, v in values.items() if k in KEYS and v.strip()}
    path = home / ".env"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    kept = [x for x in lines if x.split("=", 1)[0].strip() not in clean]
    path.write_text("\n".join([*kept, *(f"{k}={v}" for k, v in clean.items())]) + "\n", "utf-8")
    if os.name != "nt":
        path.chmod(0o600)


# --------------------------------------------------------------------- Übernahme
def find_project(folder: Path) -> Path:
    """Projektordner in ``folder`` (GitHub-ZIPs entpacken oft doppelt verschachtelt)."""
    for candidate in (folder, *sorted(folder.glob("*")), *sorted(folder.glob("*/*"))):
        if (candidate / "config" / "universe.yaml").exists():
            return candidate
    raise SetupError(
        f"In „{folder}“ liegt kein Allokations-Navigator. Bitte den Ordner angeben, in dem "
        "„pyproject.toml“ und der Ordner „config“ liegen."
    )


def suggest_projects() -> list[Path]:
    """Bisherige Projektordner an den üblichen Orten (Downloads, Desktop, Dokumente)."""
    user = Path.home()
    bases = [user]
    for root in (user, *user.glob("OneDrive*")):
        bases += [root / n for n in ("Downloads", "Desktop", "Documents", "Dokumente")]
    found: dict[Path, float] = {}
    for base in bases:
        for pattern in ("*llocation-navigator*", "*/*llocation-navigator*"):
            try:
                matches = [p for p in base.glob(pattern) if p.is_dir()]
            except OSError:
                continue
            for folder in matches:
                try:
                    project = find_project(folder)
                except (SetupError, OSError):
                    continue
                if (project / "pyproject.toml").exists() and _worth_importing(project):
                    found[project.resolve()] = project.stat().st_mtime
    return sorted(found, key=lambda p: -found[p])


def _worth_importing(project: Path) -> bool:
    return bool(read_keys(project)) or (project / "portfolio.csv").exists()


def import_project(folder_text: str, home: Path) -> list[str]:
    """Übernimmt Schlüssel, Portfolio und geladene Daten aus einem bisherigen Projektordner.

    Der alte Ordner bleibt unverändert. Berichte werden nicht übernommen, weil sie mit dem
    nächsten Lauf neu entstehen.
    """
    text = folder_text.strip().strip('"').strip()
    folder = Path(text).expanduser()
    if not text or not folder.is_dir():
        raise SetupError(f"Den Ordner „{text}“ gibt es nicht.")
    project = find_project(folder)
    if project.resolve() == home.resolve():
        raise SetupError("Das ist bereits der Ordner dieser Anwendung.")
    done = []
    if found := read_keys(project):
        save_keys(home, {**found, **read_keys(home)})
        done.append(f"{len(found)} API-Schlüssel")
    if (project / "portfolio.csv").exists() and not (home / "portfolio.csv").exists():
        shutil.copy2(project / "portfolio.csv", home / "portfolio.csv")  # samt Änderungsdatum
        stand = project / "portfolio.stand.json"
        if stand.exists():
            shutil.copy2(stand, home / stand.name)
        done.append("Portfolio")
    if (project / "data").is_dir():
        shutil.copytree(project / "data", home / "data", dirs_exist_ok=True)
        done.append("geladene Daten")
    if not done:
        raise SetupError(f"In „{project}“ gibt es weder Schlüssel noch Portfolio noch Daten.")
    return done
