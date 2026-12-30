"""Einstellungen des Nutzers, getrennt von der Konfiguration (``einstellungen.json``).

Stufe des Makro-Einflusses (E-109), Anlegerprofil und ausgeschlossene Klassen (E-116). Die Datei
liegt im Datenordner; Updates der Konfiguration ändern sie nicht. Unlesbare oder unbekannte
Angaben gelten als nicht gesetzt und werden gemeldet.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from navigator.allocation.chain import QUADRANT_LABELS
from navigator.allocation.influence import levels
from navigator.allocation.profile import Answers
from navigator.allocation.quotas import quota_problem
from navigator.allocation.recommend import BASE_ONLY
from navigator.config import AppConfig
from navigator.paths import ProjectPaths, write_atomic

log = logging.getLogger(__name__)
FILE_NAME = "einstellungen.json"
NO_TILT = "ohne"
"""Stufe „Ohne“: keine Makro-Anpassung."""
EQUITY_SPLITS = {
    "risiko": "Vollständig: alle Anlagen, Aktienregionen nach Risiko",
    "markt": "Weltmarkt: alle Anlagen, Aktienregionen nach Marktgröße",
    "einfach": "Einfach: wie Weltmarkt, Positionen unter 3 % zusammengelegt",
    "kompakt": "Kompakt: wenige Fonds, Aktien in einem Weltfonds",
}


def settings_file(paths: ProjectPaths) -> Path:
    """Pfad der Einstellungen; Demo-Daten haben eigene."""
    return paths.home / (f"demo_{FILE_NAME}" if paths.demo else FILE_NAME)


def level_labels(config: AppConfig) -> dict[str, str]:
    """Wählbare Stufen des Makro-Einflusses mit Bezeichnung."""
    return {NO_TILT: "Ohne"} | {k: v.label for k, v in levels(config).items()}


def level_variant(config: AppConfig, level: str) -> str:
    """Variante der Empfehlung auf einer Stufe; die erste Stufe der Konfiguration ist ``ab``."""
    if level == NO_TILT:
        return BASE_ONLY
    known = list(levels(config))
    if level not in known:
        raise ValueError(f"unbekannte Stufe: {level}")
    return "ab" if level == known[0] else f"ab@{level}"


def _read(paths: ProjectPaths) -> dict[str, Any]:
    path = settings_file(paths)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        log.warning("%s ist nicht lesbar; es gilt die Konfiguration", path.name)
        return {}
    return data


def _invalid_choice(data: dict[str, Any], config: AppConfig) -> str | None:
    """Meldung zu Vorgaben, die das Programm nicht anwenden kann (E-212)."""
    bad = []
    known, exclude = config.universe.enabled_assets(), data.get("ausschluss", [])
    if not isinstance(exclude, list) or any(
        not isinstance(a, str) or a not in known or a == "cash" for a in exclude
    ):
        bad.append("Ausschlüsse")
    if data.get("quoten") and _parse_quotas(data["quoten"], config) is None:
        bad.append("Quoten")
    profile, split = data.get("profil"), data.get("aktienregionen")
    if profile is not None and profile not in list(config.base.profiles):
        bad.append("Profil")
    if split is not None and split not in list(EQUITY_SPLITS):
        bad.append("Umsetzung")
    if not bad:
        return None
    return (
        f"Gespeicherte Vorgaben lassen sich nicht anwenden: {', '.join(bad)}. Sie gelten zurzeit "
        "nicht. Bitte unter „Mein Profil“ neu festlegen und vorher nicht handeln."
    )


def settings_problem(paths: ProjectPaths, config: AppConfig | None = None) -> str | None:
    """Meldung, wenn die gespeicherten Einstellungen nicht lesbar sind (E-143)."""
    path = settings_file(paths)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if isinstance(data, dict):
        return _invalid_choice(data, config) if config is not None else None
    return (
        "Deine gespeicherten Einstellungen sind nicht lesbar. Profil, Ausschlüsse, Umsetzung und "
        "Makro-Einfluss stehen deshalb auf der Voreinstellung. Bitte unter „Mein Profil“ neu "
        "festlegen und vorher nicht handeln. Die beschädigte Datei bleibt als Sicherung erhalten."
    )


def _write(paths: ProjectPaths, **changes: Any) -> None:
    if settings_problem(paths):
        path = settings_file(paths)
        path.replace(path.with_suffix(".defekt.json"))
    text = json.dumps(_read(paths) | changes, ensure_ascii=False, indent=1)
    write_atomic(settings_file(paths), text)


def read_level(config: AppConfig, paths: ProjectPaths) -> str | None:
    """Gewählte Stufe oder ``None`` (Konfiguration gilt)."""
    value = _read(paths).get("makro_einfluss")
    if value is not None and (not isinstance(value, str) or value not in level_labels(config)):
        log.warning("Unbekannte Stufe „%s“; es gilt die Konfiguration", value)
        return None
    return value


def save_level(config: AppConfig, paths: ProjectPaths, level: str) -> None:
    """Speichert die Stufe des Makro-Einflusses."""
    level_variant(config, level)  # prüft den Namen
    _write(paths, makro_einfluss=level)


def read_profile(config: AppConfig, paths: ProjectPaths) -> tuple[str | None, list[str]]:
    """Gewähltes Anlegerprofil (oder ``None``) und ausgeschlossene Klassen."""
    data = _read(paths)
    profile, exclude = data.get("profil"), data.get("ausschluss", [])
    if profile is not None and (
        not isinstance(profile, str) or profile not in config.base.profiles
    ):
        log.warning("Unbekanntes Profil „%s“; es gilt die Konfiguration", profile)
        profile = None
    known = config.universe.enabled_assets()
    if not isinstance(exclude, list):
        exclude = []
    return profile, [a for a in exclude if isinstance(a, str) and a in known and a != "cash"]


def check_exclusions(config: AppConfig, profile: str, exclude: list[str]) -> str | None:
    """Fehlermeldung, wenn mit den Ausschlüssen keine sinnvolle Aufteilung bleibt."""
    left = [a for a in config.universe.enabled_assets() if a not in exclude and a != "cash"]
    for quadrant, members in config.base.baskets.items():
        if not set(members) & set(left):
            return (
                f"Zu viele Ausschlüsse: Für das Umfeld „{QUADRANT_LABELS[quadrant]}“ bleibt keine "
                "Anlage übrig."
            )
    if config.base.profiles[profile].equity > 0 and not set(config.base.equity_mix) & set(left):
        return "Dieses Profil braucht mindestens eine Aktienklasse."
    return None


def read_equity_split(paths: ProjectPaths) -> str | None:
    """Verteilung der Aktienregionen oder ``None`` (Konfiguration gilt)."""
    value = _read(paths).get("aktienregionen")
    return value if value in EQUITY_SPLITS else None


def read_quotas(config: AppConfig, paths: ProjectPaths) -> dict[str, tuple[float, float]]:
    """Gespeicherte Quoten je Gruppe (E-160); unbrauchbare Angaben werden gemeldet."""
    data = _read(paths).get("quoten")
    if not data:
        return {}
    out = _parse_quotas(data, config)
    if out is None:
        log.warning("Die gespeicherten Quoten gelten nicht")
    return out or {}


def _parse_quotas(data: Any, config: AppConfig) -> dict[str, tuple[float, float]] | None:
    """Quoten aus der Datei oder ``None``, wenn sie nicht lesbar oder nicht erfüllbar sind."""
    try:
        out = {str(k): (float(v[0]), float(v[1])) for k, v in data.items()}
    except (AttributeError, TypeError, ValueError, IndexError, KeyError):
        return None
    return None if quota_problem(config, out) else out


def read_confirmed_prices(paths: ProjectPaths) -> list[str]:
    """Auffällige Kurse, die der Nutzer geprüft hat, als „Klasse JJJJ-MM“ (E-163)."""
    data = _read(paths).get("kurse_geprueft", [])
    return [str(x) for x in data] if isinstance(data, list) else []


def confirm_price(paths: ProjectPaths, key: str) -> None:
    """Merkt sich, dass ein auffälliger Kurs stimmt."""
    _write(paths, kurse_geprueft=sorted({*read_confirmed_prices(paths), key}))


def profile_text(config: AppConfig) -> str:
    """Profil in Worten, mit Ausschlüssen und Aktienregionen."""
    base = config.base
    out = base.chosen_profile.label
    if base.exclude:
        out += " ohne " + ", ".join(config.universe.assets[a].name for a in base.exclude)
    if base.equity_split == "markt":
        out += ", Aktienregionen nach Marktgröße"
    elif base.equity_split == "einfach":
        out += ", einfache Umsetzung"
    elif base.equity_split == "kompakt":
        out += ", kompakte Umsetzung"
    if base.quotas:
        out += ", mit Quoten"
    return out


def variant_level(config: AppConfig, variant: str) -> str:
    """Bezeichnung der Stufe des Makro-Einflusses zu einer Variante (oder die Variante selbst)."""
    names = {level_variant(config, k): label for k, label in level_labels(config).items()}
    return names.get(variant, variant)


def read_currency(config: AppConfig, paths: ProjectPaths) -> str | None:
    """Gespeicherte Basiswährung oder ``None`` (Konfiguration gilt)."""
    value = _read(paths).get("waehrung")
    return value if value in config.currency.supported else None


def read_commercial(paths: ProjectPaths) -> bool:
    """Gewerbliche Nutzung: Quellen nur für private Nutzung bleiben aus (E-144)."""
    return _read(paths).get("gewerblich") is True


def save_commercial(paths: ProjectPaths, value: bool) -> None:
    """Speichert die Art der Nutzung."""
    _write(paths, gewerblich=bool(value))


def without_private_sources(config: AppConfig) -> AppConfig:
    """Konfiguration ohne Quellen, die ausdrücklich nur privat genutzt werden dürfen."""
    out = config.model_copy(deep=True)
    for source in out.sources.sources.values():
        if source.private_only:
            source.enabled = False
    static = out.sources.sources.get("static")
    if static is not None:
        blocked = set(static.options.get("private_only_datasets", []))
        datasets = static.options.get("datasets", {})
        static.options["datasets"] = {k: v for k, v in datasets.items() if k not in blocked}
    return out


def save_at_once(paths: ProjectPaths, quarter: str) -> None:
    """Merkt sich „Auf einmal“ für das Quartal ``quarter``; leer heißt in Schritten (E-178)."""
    _write(paths, auf_einmal=quarter)


def read_answers(paths: ProjectPaths) -> Answers | None:
    """Gespeicherte Antworten; ``None``, wenn die Fragen noch offen sind."""
    data = _read(paths).get("profilfragen")
    try:
        assert isinstance(data, dict)
        out = Answers(
            int(data["rueckgang"]),
            float(data["rendite"]),
            int(data["jahre"]),
            str(data["datum"]),
            str(data["vorschlag"]),
        )
    except (AssertionError, KeyError, TypeError, ValueError):
        return None
    sensible = 0 < out.loss <= 100 and 0 <= out.wanted <= 100 and 0 < out.years <= 100
    return out if sensible and re.fullmatch(r"\d{4}-\d{2}-\d{2}", out.day) else None


def loss_limit(paths: ProjectPaths) -> float | None:
    """Rückgang, den der Anleger aushält (Anteil), oder ``None`` ohne Angabe."""
    answers = read_answers(paths)
    return None if answers is None else answers.loss / 100.0


def save_answers(paths: ProjectPaths, answers: Answers) -> None:
    """Speichert die Antworten auf die Profilfragen."""
    _write(
        paths,
        profilfragen={
            "rueckgang": answers.loss,
            "rendite": answers.wanted,
            "jahre": answers.years,
            "datum": answers.day,
            "vorschlag": answers.proposal,
        },
    )


def level_chosen(config: AppConfig, paths: ProjectPaths) -> bool:
    """Hat der Nutzer den Makro-Einfluss schon gewählt?"""
    return read_level(config, paths) is not None


def profile_chosen(paths: ProjectPaths) -> bool:
    """Hat der Nutzer sein Anlegerprofil schon bewusst gewählt? (E-172)"""
    return isinstance(_read(paths).get("profil"), str)


def implementation_chosen(paths: ProjectPaths) -> bool:
    """Hat der Nutzer schon gewählt, wie er umsetzen will?"""
    return read_equity_split(paths) is not None


def with_choice(
    config: AppConfig,
    profile: str,
    exclude: list[str],
    equity_split: str,
    currency: str | None = None,
    quotas: dict[str, tuple[float, float]] | None = None,
) -> AppConfig:
    """Konfiguration mit einem anderen Profil, ohne etwas zu speichern."""
    if profile not in config.base.profiles:
        raise ValueError(f"unbekanntes Profil: {profile}")
    if problem := check_exclusions(config, profile, exclude):
        raise ValueError(problem)
    if equity_split not in EQUITY_SPLITS:
        raise ValueError(f"unbekannte Verteilung: {equity_split}")
    out = config.model_copy(deep=True)
    out.base.profile, out.base.exclude = profile, sorted(exclude)
    out.base.equity_split = equity_split  # type: ignore[assignment]
    if quotas is not None:
        out.base.quotas = quotas
    if problem := quota_problem(out, out.base.quotas):
        raise ValueError(problem)
    if currency is not None:
        if currency not in config.currency.supported:
            raise ValueError(f"unbekannte Währung: {currency}")
        out.currency.base = currency
    return out


def save_profile(
    config: AppConfig,
    paths: ProjectPaths,
    profile: str,
    exclude: list[str],
    equity_split: str = "risiko",
    currency: str | None = None,
    quotas: dict[str, tuple[float, float]] | None = None,
) -> None:
    """Speichert Anlegerprofil, Ausschlüsse, Quoten und Verteilung der Aktienregionen."""
    if equity_split not in EQUITY_SPLITS:
        raise ValueError(f"unbekannte Verteilung: {equity_split}")
    if profile not in config.base.profiles:
        raise ValueError(f"unbekanntes Profil: {profile}")
    if problem := check_exclusions(config, profile, exclude):
        raise ValueError(problem)
    changes: dict[str, Any] = {
        "profil": profile,
        "ausschluss": sorted(exclude),
        "aktienregionen": equity_split,
    }
    if quotas is not None:
        changes["quoten"] = {k: list(v) for k, v in quotas.items()}
    if currency is not None:
        if currency not in config.currency.supported:
            raise ValueError(f"unbekannte Währung: {currency}")
        changes["waehrung"] = currency
    _write(paths, **changes)


def apply_settings(config: AppConfig, paths: ProjectPaths) -> AppConfig:
    """Konfiguration mit den Einstellungen des Nutzers."""
    level = read_level(config, paths)
    profile, exclude = read_profile(config, paths)
    split = read_equity_split(paths)
    currency = read_currency(config, paths)
    if read_commercial(paths):
        config = without_private_sources(config)
    quotas = read_quotas(config, paths)
    at_once = _read(paths).get("auf_einmal")
    if not isinstance(at_once, str) or not at_once:
        at_once = None
    chosen = (level, profile, split, currency, at_once)
    if all(x is None for x in chosen) and not exclude and not quotas:
        return config
    out = config.model_copy(deep=True)
    if level is not None:
        out.base.outputs["main_variant"] = level_variant(config, level)
    if at_once is not None:  # gilt nur, solange das genannte Quartal läuft
        out.base.outputs["at_once"] = at_once
    if profile is not None:
        out.base.profile = profile
    if exclude:
        out.base.exclude = exclude
    if split is not None:
        out.base.equity_split = split  # type: ignore[assignment]
    if quotas and quota_problem(out, quotas) is None:
        out.base.quotas = quotas
    if currency is not None:
        out.currency.base = currency
    return out
