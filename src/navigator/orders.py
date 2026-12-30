"""Wann es eine Auftragsliste gibt: dieselben Sperren für Oberfläche, Berichte und Kommandozeile.

Eine Auftragsliste zeigt das Tool nur, wenn alle Prüfungen eingehalten sind, die Einstellungen
lesbar und bewusst gewählt sind, kein auffälliger Kurs offen ist und die Portfoliowerte zum
Stichtag passen (E-163, E-166, E-169, E-184).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pandas as pd

from navigator.allocation.portfolio import Portfolio
from navigator.allocation.recommend import inputs_broken, private_result
from navigator.config import AppConfig
from navigator.data.validate import Suspicious
from navigator.paths import ProjectPaths, write_atomic
from navigator.settings import (
    implementation_chosen,
    level_chosen,
    profile_chosen,
    read_confirmed_prices,
    settings_problem,
)


def suspicious_file(paths: ProjectPaths) -> Path:
    """Auffällige Kurse des letzten Laufs, für die Oberfläche."""
    return paths.reports / "auffaellige_kurse.json"


def write_suspicious(paths: ProjectPaths, found: list[Suspicious]) -> None:
    """Speichert die auffälligen Kurse des Laufs (auch eine leere Liste)."""
    paths.reports.mkdir(parents=True, exist_ok=True)
    write_atomic(suspicious_file(paths), json.dumps([asdict(x) for x in found]))


def suspicious_unreadable(paths: ProjectPaths) -> bool:
    """Ist die Liste der auffälligen Kurse vorhanden, aber beschädigt?"""
    path = suspicious_file(paths)
    if not path.exists():
        return False
    try:
        return not all(Suspicious(**x) for x in json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return True


def open_suspicious(config: AppConfig, paths: ProjectPaths) -> list[Suspicious]:
    """Auffällige Kurse, die noch niemand bestätigt hat; ausgeschlossene Klassen zählen nicht."""
    try:
        rows = json.loads(suspicious_file(paths).read_text(encoding="utf-8"))
        found = [Suspicious(**x) for x in rows]
    except (OSError, ValueError, TypeError):
        return []
    done = read_confirmed_prices(paths)
    return [x for x in found if x.key not in done and x.asset not in config.base.exclude]


def choices_made(config: AppConfig, paths: ProjectPaths) -> bool:
    """Sind Profil, Umsetzung und Makro-Einfluss bewusst gewählt?"""
    return profile_chosen(paths) and implementation_chosen(paths) and level_chosen(config, paths)


def result_matches(values: Mapping[str, Any], config: AppConfig) -> bool:
    """Gehört das gespeicherte Ergebnis zum eingestellten Profil?"""
    base = config.base
    keys = ("profile", "exclude", "equity_split", "base_currency", "quotas")
    return tuple(values.get(k) for k in keys) == (
        base.profile,
        sorted(base.exclude),
        base.equity_split,
        config.currency.base,
        {k: list(v) for k, v in base.quotas.items()},
    )


def outdated_values(portfolio: Portfolio, config: AppConfig, asof: pd.Timestamp) -> str:
    """Warum die Beträge nicht zum Stichtag passen: andere Währung oder zu alt; sonst leer."""
    stamp, base = portfolio.stamp, config.currency.base
    if stamp is None:
        return ""
    if portfolio.total is not None and stamp.currency and stamp.currency != base:
        return (
            f"Dein Portfolio ist in {stamp.currency} eingetragen, gerechnet wird jetzt in {base}."
        )
    if stamp.day < asof:
        return (
            f"Deine Portfoliowerte sind vom {stamp.day:%d.%m.%Y}, der Stichtag ist der "
            f"{asof:%d.%m.%Y}. Seither haben sich die Kurse bewegt."
        )
    return ""


def orders_blocked(
    config: AppConfig,
    paths: ProjectPaths,
    checks: Mapping[str, bool],
    values: Mapping[str, Any] | None = None,
    need_choice: bool = True,
) -> str:
    """Warum es gerade keine Auftragsliste gibt; leer, wenn nichts dagegen spricht.

    ``checks`` sind die Prüfungen der Empfehlung, ``values`` die Kennwerte des Ergebnisses. Auf der
    Kommandozeile gilt die Konfiguration als bewusste Wahl (``need_choice``).
    """
    if broken := [name for name, ok in checks.items() if not ok]:
        return (
            f"Keine Auftragsliste, solange eine Prüfung verletzt ist ({', '.join(broken)}). Bitte "
            "unter „Mein Profil“ Quoten und Ausschlüsse ändern oder neue Daten laden."
        )
    if settings_problem(paths, config):
        return "Keine Auftragsliste, bis dein Profil unter „Mein Profil“ neu festgelegt ist."
    if suspicious_unreadable(paths):
        return "Keine Auftragsliste, bis neue Daten geladen sind: Die Kursprüfung ist beschädigt."
    if private_result(config, paths):
        return (
            "Keine Auftragsliste, bis neue Daten geladen sind: Das Ergebnis beruht noch auf Kursen "
            "nur für private Nutzung."
        )
    if inputs_broken(paths):
        return (
            "Keine Auftragsliste, bis neue Daten geladen sind: Gespeicherte Renditen sind "
            "beschädigt, deshalb fehlt die Risikoprüfung."
        )
    if any(x.blocking for x in open_suspicious(config, paths)):
        return "Keine Auftragsliste, solange ein auffälliger Kurs nicht geklärt ist."
    if need_choice and not choices_made(config, paths):
        return (
            "Triff zuerst in der Übersicht die drei Entscheidungen zu Risiko, Umsetzung und "
            "Wirtschaftslage. Danach steht hier deine Auftragsliste."
        )
    if values is not None and not result_matches(values, config):
        return "Keine Auftragsliste, bis mit deinem Profil neu gerechnet ist."
    return ""
