"""Rechenläufe im Hintergrund, gestartet aus dem Dashboard.

Ein Lauf ist ein eigener Prozess der Kommandozeile (``navigator monthly`` oder
``navigator backtest``); das Dashboard bleibt währenddessen bedienbar. Der Monatslauf schreibt
seinen Fortschritt nach ``data/runs/progress.json``. Es läuft immer höchstens ein Lauf.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from navigator.paths import ProjectPaths

LABELS = {"monthly": "Neue Daten laden und rechnen", "backtest": "Backtest"}
PROGRESS_FILE = "progress.json"


def progress_file(paths: ProjectPaths) -> Path:
    """Fortschritt des laufenden oder letzten Monatslaufs."""
    return paths.runs / PROGRESS_FILE


def read_progress(paths: ProjectPaths) -> dict[str, Any]:
    """Fortschritt; leer, wenn es keinen gibt oder gerade geschrieben wird."""
    try:
        data = json.loads(progress_file(paths).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def cli_command() -> list[str]:
    """Aufruf der Kommandozeile, auch in der installierten Windows-Anwendung."""
    if getattr(sys, "frozen", False):
        name = "navigator-cli.exe" if os.name == "nt" else "navigator-cli"
        return [str(Path(sys.executable).with_name(name))]
    return [sys.executable, "-m", "navigator.cli"]


@dataclass
class Job:
    """Ein laufender oder beendeter Rechenlauf."""

    kind: str
    process: subprocess.Popen[bytes]
    log: Path
    started: float = field(default_factory=time.time)
    finished: float | None = None
    cancelled: bool = False

    @property
    def running(self) -> bool:
        if self.process.poll() is None:
            return True
        if self.finished is None:
            self.finished = time.time()
        return False

    @property
    def ok(self) -> bool:
        return not self.running and self.process.returncode == 0

    @property
    def seconds(self) -> float:
        """Laufzeit bis jetzt oder bis zum Ende."""
        return (self.finished if not self.running and self.finished else time.time()) - self.started

    def error_text(self) -> str:
        """Letzte Zeilen des Protokolls für die Fehlermeldung."""
        try:
            lines = self.log.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        return "\n".join(line for line in lines if line.strip())[-1500:]


_current: Job | None = None
_lock = threading.Lock()


def current() -> Job | None:
    """Der laufende oder zuletzt beendete Lauf dieses Programmstarts."""
    return _current


def start(kind: str, paths: ProjectPaths) -> Job:
    """Startet einen Lauf; läuft schon einer, bleibt es bei diesem."""
    global _current
    if kind not in LABELS:
        raise ValueError(f"unbekannter Lauf: {kind}")
    with _lock:
        if _current is not None and _current.running:
            return _current
        paths.runs.mkdir(parents=True, exist_ok=True)
        progress_file(paths).unlink(missing_ok=True)
        log = paths.runs / f"job_{kind}.log"
        command = [*cli_command(), kind, "--root", str(paths.root)]
        if paths.demo:
            command.append("--demo")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with log.open("wb") as handle:
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=handle,
                stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONUTF8": "1", "NAVIGATOR_MANDATE": paths.mandate},
                creationflags=flags,
            )
        _current = Job(kind, process, log)
        return _current


def stop() -> None:
    """Bricht einen laufenden Lauf ab; vorhandene Ergebnisse bleiben erhalten."""
    if _current is not None and _current.running:
        _current.cancelled = True
        _current.process.terminate()
