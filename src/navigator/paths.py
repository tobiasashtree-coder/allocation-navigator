"""Verzeichnisse des Projekts.

Alle Pfade leiten sich aus einem Projektwurzelverzeichnis ab. Es wird über die
Umgebungsvariable ``NAVIGATOR_HOME`` gesetzt; ohne sie gilt das erste übergeordnete
Verzeichnis des Arbeitsverzeichnisses, das einen Ordner ``config`` enthält.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from pathlib import Path


def write_atomic(path: Path, text: str) -> None:
    """Schreibt eine Datei erst vollständig und ersetzt dann die alte (E-158).

    Windows verweigert das Ersetzen, solange ein anderes Programm die Datei liest. Das dauert
    nur einen Augenblick; deshalb folgen bis zu 40 weitere Versuche in rund zwei Sekunden.
    """
    draft = path.with_suffix(".tmp")
    draft.write_text(text, encoding="utf-8")
    for _ in range(40):
        try:
            draft.replace(path)
            return
        except PermissionError:
            time.sleep(0.05)
    draft.replace(path)


MANDATE_FOLDER = "mandate"
MANDATE_ID = r"m[1-9]\d{0,3}"
"""Kennung eines weiteren Mandats, zugleich sein Ordnername (E-192)."""


class ProjectNotFoundError(FileNotFoundError):
    """Der Ordner enthält kein Projekt."""


def find_project_root(start: Path | None = None) -> Path:
    """Liefert die Projektwurzel (Ordner mit ``config/``)."""
    env = os.environ.get("NAVIGATOR_HOME")
    if env:
        return Path(env).expanduser().resolve()
    here = (start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        if (candidate / "config" / "universe.yaml").exists():
            return candidate
    return here


@dataclass(frozen=True)
class ProjectPaths:
    """Bündelt alle Verzeichnisse eines Laufs.

    Im Demo-Modus liegen die Daten bewusst in einem eigenen Ordner (``data_demo``),
    damit synthetische Testdaten nie mit echten Daten vermischt werden.
    """

    root: Path
    demo: bool = False
    mandate: str = ""  # Kennung eines weiteren Mandats; leer ist das Hauptdepot

    @property
    def home(self) -> Path:
        """Ordner für Einstellungen, Portfolio und Berichte des Mandats."""
        return self.root / MANDATE_FOLDER / self.mandate if self.mandate else self.root

    @property
    def config(self) -> Path:
        """Konfigurationsordner."""
        return self.root / "config"

    @property
    def data(self) -> Path:
        """Datenordner (nicht in Git)."""
        return self.root / ("data_demo" if self.demo else "data")

    @property
    def raw(self) -> Path:
        """Rohdaten-Cache je Quelle und Reihe."""
        return self.data / "raw"

    @property
    def static(self) -> Path:
        """Statische Downloads und manuell abgelegte Dateien."""
        return self.data / "static"

    @property
    def processed(self) -> Path:
        """Aufbereitete Daten (Point-in-Time-Speicher, Universum)."""
        return self.data / "processed"

    @property
    def pit(self) -> Path:
        """Point-in-Time-Speicher der Makroreihen."""
        return self.processed / "pit"

    @property
    def snapshots(self) -> Path:
        """Eingefrorene Datenstände."""
        return self.data / "snapshots"

    @property
    def runs(self) -> Path:
        """Laufprotokolle."""
        return self.data / "runs"

    @property
    def reports(self) -> Path:
        """Berichte (Validierung, später Monatsberichte)."""
        return self.home / ("reports_demo" if self.demo else "reports")

    @property
    def portfolio(self) -> Path:
        """Aktuelles Portfolio des Nutzers (bleibt lokal, nicht in Git)."""
        return self.home / ("portfolio_demo.csv" if self.demo else "portfolio.csv")

    @property
    def trades(self) -> Path:
        """Als ausgeführt bestätigte Umschichtungen (bleiben lokal, nicht in Git)."""
        return self.home / ("umschichtungen_demo.json" if self.demo else "umschichtungen.json")

    @property
    def positions(self) -> Path:
        """Einzelne Fonds und Wertpapiere des Nutzers (bleiben lokal, nicht in Git)."""
        return self.home / ("positionen_demo.csv" if self.demo else "positionen.csv")

    @property
    def track(self) -> Path:
        """Verlauf der eigenen Portfoliowerte (bleibt lokal, nicht in Git)."""
        return self.home / ("verlauf_demo.json" if self.demo else "verlauf.json")

    def ensure(self) -> None:
        """Legt alle Datenverzeichnisse an; nur in einem Projektordner, nie irgendwo sonst."""
        if not (self.config / "universe.yaml").exists():
            raise ProjectNotFoundError(
                f"In „{self.root}“ liegt kein Allokations-Navigator (config/universe.yaml fehlt). "
                "Bitte in den Projektordner wechseln oder --root angeben."
            )
        for path in (self.raw, self.static, self.pit, self.snapshots, self.runs, self.reports):
            path.mkdir(parents=True, exist_ok=True)


def project_paths(root: Path | None = None, demo: bool = False) -> ProjectPaths:
    """Erzeugt die Pfade für die Projektwurzel ``root`` (Standard: automatisch gefunden).

    ``NAVIGATOR_MANDATE`` wählt ein weiteres Mandat, zum Beispiel ``m1``.
    """
    mandate = os.environ.get("NAVIGATOR_MANDATE", "")
    if mandate and not re.fullmatch(MANDATE_ID, mandate):
        raise ProjectNotFoundError(f"Unbekanntes Mandat: {mandate}")
    return ProjectPaths(root=root or find_project_root(), demo=demo, mandate=mandate)
