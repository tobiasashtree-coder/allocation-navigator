"""Eigenes Ergebnis und Gesamtsicht über alle Mandate in Worten und Tabellen (E-210, E-211)."""

from __future__ import annotations

from dataclasses import replace

import pandas as pd

from navigator.allocation.portfolio import Portfolio, read_portfolio
from navigator.allocation.quotas import group_names, group_totals
from navigator.allocation.recommend import RecommendInputs, inputs_folder
from navigator.config import AppConfig, load_config
from navigator.data.validate import markdown_table
from navigator.formatting import de, pct
from navigator.mandates import mandates
from navigator.paths import ProjectPaths
from navigator.runlog import utc_now
from navigator.settings import apply_settings, profile_text
from navigator.track import (
    Comparison,
    Result,
    TrackError,
    compare_with_basis,
    own_result,
    read_track,
)

NOT_YET = (
    "Der Verlauf beginnt mit dem zweiten Stand: Trag einmal im Monat die heutigen Beträge unter "
    "„Mein Portfolio“ ein, am besten rund um das Monatsende, und dazu, was du ein- oder ausgezahlt "
    "hast."
)
HOW = (
    "Rendite ohne Ein- und Auszahlungen (zeitgewichtet), vor Steuern, aus deinen eingetragenen "
    "Beträgen; die Notreserve zählt nicht mit. Eine Zahlung gilt als am Tag des Eintrags geflossen."
)


def money(value: float, currency: str, sign: bool = False) -> str:
    """Betrag ohne Nachkommastellen mit Währung."""
    text = f"{abs(value):,.0f}".replace(",", ".")
    mark = "−" if value <= -0.5 else "+" if sign and value >= 0.5 else ""
    return f"{mark}{text} {currency}"


def own_track(
    config: AppConfig, paths: ProjectPaths
) -> tuple[Result | None, Comparison | None, str]:
    """Ergebnis, Vergleich mit der Basis und gegebenenfalls eine Fehlermeldung."""
    try:
        entries = read_track(paths.track)
    except TrackError as exc:
        return None, None, str(exc)
    result = own_result(entries, config.currency.base)
    if result is None:
        return None, None, ""
    inputs = RecommendInputs.load(inputs_folder(paths))
    compared = None
    if inputs is not None and inputs.currency == config.currency.base:
        compared = compare_with_basis(entries, result, inputs.returns)
    return result, compared, ""


def comparison_text(compared: Comparison | None) -> str:
    """Eigene Rendite gegen die Basis des Profils in einem Satz."""
    if compared is None:
        return (
            "Ein Vergleich mit der Basis folgt, sobald zwei Stände nahe an Monatsenden liegen, für "
            "die Kurse vorliegen."
        )
    gap = compared.own - compared.basis
    word = "mehr" if gap >= 0 else "weniger"
    return (
        f"Vom {compared.start:%d.%m.%Y} bis {compared.end:%d.%m.%Y} (nahe gelegene Stände): dein "
        f"Portfolio {pct(compared.own)}, die Basis deines Profils {pct(compared.basis)}, also "
        f"{de(abs(gap) * 100)} Prozentpunkte {word}. Die Basis ist ohne Kosten gerechnet, mit den "
        "Gewichten, die damals galten."
    )


def result_lines(config: AppConfig, paths: ProjectPaths) -> list[str]:
    """Abschnitt „Dein Ergebnis“ für den Monatsbericht."""
    result, compared, problem = own_track(config, paths)
    lines = ["## Dein Ergebnis", ""]
    if problem:
        return [*lines, f"**{problem}**", ""]
    if result is None:
        return [*lines, NOT_YET, ""]
    currency = config.currency.base
    yearly = "" if result.annual != result.annual else f", {pct(result.annual)} pro Jahr"
    return [
        *lines,
        f"Vom {result.start:%d.%m.%Y} bis {result.end:%d.%m.%Y}: Rendite {pct(result.total)}"
        f"{yearly}. Ergebnis {money(result.gain, currency, True)}, Ein- und Auszahlungen "
        f"{money(result.flows, currency, True)}, Wert jetzt {money(result.value, currency)}.",
        "",
        comparison_text(compared),
        "",
        HOW,
        "",
    ]


def overall(paths: ProjectPaths) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """Alle Mandate: Werte und Rendite, gemeinsame Aufteilung nach Gruppen, Hinweise (E-211).

    Summiert werden nur Mandate mit Beträgen in derselben Währung wie das erste.
    """
    rows, notes = [], []
    held: list[tuple[Portfolio, AppConfig]] = []
    currency = ""
    for key, name in mandates(paths).items():
        own = replace(paths, mandate=key)
        config = apply_settings(load_config(own.config), own)
        if not own.portfolio.exists():
            notes.append(f"{name}: kein Portfolio eingetragen.")
            continue
        try:
            portfolio = read_portfolio(own.portfolio, config)
        except ValueError as exc:
            notes.append(f"{name}: Portfolio nicht lesbar ({exc}).")
            continue
        if portfolio.total is None:
            notes.append(f"{name}: nur Prozentwerte eingetragen, zählt nicht zur Summe.")
            continue
        base = config.currency.base
        currency = currency or base
        if base != currency:
            notes.append(f"{name}: Beträge in {base}, zählt nicht zur Summe in {currency}.")
            continue
        result, _, problem = own_track(config, own)
        if problem:
            notes.append(f"{name}: {problem}")
        stamp = portfolio.stamp
        rows.append(
            {
                "Mandat": name,
                "Profil": profile_text(config),
                "Stand": "–" if stamp is None else f"{stamp.day:%d.%m.%Y}",
                f"Wert {currency}": portfolio.total,
                "Anteil %": 0.0,
                "Rendite %": float("nan") if result is None else result.total * 100,
                "seit": "–" if result is None else f"{result.start:%d.%m.%Y}",
                "Notreserve": portfolio.reserve,
            }
        )
        held.append((portfolio, config))
    table = pd.DataFrame(rows)
    if table.empty:
        return table, pd.DataFrame(), notes
    column = f"Wert {currency}"
    table["Anteil %"] = table[column] / table[column].sum() * 100
    config = held[0][1]
    totals = pd.Series(0.0, index=group_names(config))
    for portfolio, _ in held:
        part = group_totals(portfolio.weights, config) * float(portfolio.total or 0.0)
        totals = totals.add(part, fill_value=0.0)
    totals = totals.reindex(group_names(config))
    groups = pd.DataFrame({column: totals, "Anteil %": totals / totals.sum() * 100})
    groups.index.name = "Gruppe"
    return table, groups, notes


def overall_markdown(paths: ProjectPaths) -> str:
    """Gesamtbericht über alle Mandate."""
    table, groups, notes = overall(paths)
    lines = [
        "# Alle Mandate zusammen",
        "",
        f"Erstellt: {utc_now():%d.%m.%Y}. Grundlage sind die eingetragenen Portfoliowerte.",
        "",
    ]
    if paths.demo:
        lines += ["> **DEMO-DATEN.** Synthetische Reihen, keine echten Marktdaten.", ""]
    if not table.empty:
        column = next(c for c in table.columns if c.startswith("Wert "))
        shown = table.assign(
            **{
                column: [money(x, "").strip() for x in table[column]],
                "Rendite %": ["–" if x != x else de(x) for x in table["Rendite %"]],
                "Notreserve": [money(x, "").strip() for x in table["Notreserve"]],
            }
        )
        total = float(table[column].sum())
        split = groups.assign(**{column: [money(x, "").strip() for x in groups[column]]})
        lines += [
            f"**Summe: {money(total, column.removeprefix('Wert '))}**, ohne Notreserven.",
            "",
            markdown_table(shown.set_index("Mandat"), "{:.1f}"),
            "",
            "## Gemeinsame Aufteilung",
            "",
            markdown_table(split, "{:.1f}"),
            "",
        ]
    lines += [f"- {n}" for n in notes]
    return "\n".join([*lines, "", HOW, ""])
