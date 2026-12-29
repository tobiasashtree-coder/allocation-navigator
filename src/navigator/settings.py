"""Einstellungen des Nutzers, getrennt von der Konfiguration (``einstellungen.json``).

Zurzeit nur die Stufe des Makro-Einflusses (E-109). Die Datei liegt im Datenordner; Updates der
Konfiguration ändern sie nicht.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from navigator.allocation.influence import levels
from navigator.config import AppConfig
from navigator.paths import ProjectPaths

log = logging.getLogger(__name__)
FILE_NAME = "einstellungen.json"


def settings_file(paths: ProjectPaths) -> Path:
    """Pfad der Einstellungen; Demo-Daten haben eigene."""
    return paths.root / (f"demo_{FILE_NAME}" if paths.demo else FILE_NAME)


def level_variant(config: AppConfig, level: str) -> str:
    """Variante der Hauptmethode auf einer Stufe; die erste Stufe ist ``ab`` selbst."""
    known = list(levels(config))
    if level not in known:
        raise ValueError(f"unbekannte Stufe: {level}")
    return "ab" if level == known[0] else f"ab@{level}"


def read_level(config: AppConfig, paths: ProjectPaths) -> str | None:
    """Gewählte Stufe oder ``None`` (Konfiguration gilt)."""
    path = settings_file(paths)
    if not path.exists():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get("makro_einfluss")
    except (OSError, ValueError, AttributeError):
        log.warning("%s ist nicht lesbar; es gilt die Konfiguration", path.name)
        return None
    if value is not None and (not isinstance(value, str) or value not in levels(config)):
        log.warning("Unbekannte Stufe „%s“ in %s; es gilt die Konfiguration", value, path.name)
        return None
    return value


def save_level(config: AppConfig, paths: ProjectPaths, level: str) -> None:
    """Speichert die Stufe des Makro-Einflusses."""
    level_variant(config, level)  # prüft den Namen
    text = json.dumps({"makro_einfluss": level}, ensure_ascii=False, indent=1)
    settings_file(paths).write_text(text, encoding="utf-8")


def apply_settings(config: AppConfig, paths: ProjectPaths) -> AppConfig:
    """Konfiguration mit der Hauptvariante, die der Nutzer gewählt hat."""
    level = read_level(config, paths)
    if level is None:
        return config
    out = config.model_copy(deep=True)
    out.base.outputs["main_variant"] = level_variant(config, level)
    return out
