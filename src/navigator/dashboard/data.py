"""Daten für das Dashboard: Schnappschüsse der Kommandozeile und Szenarien.

Alle Zahlen kommen aus dem Paket; das Dashboard rechnet nichts selbst.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from navigator.allocation.portfolio import (
    TradePlan,
    parse_number,
    portfolio_from_values,
    read_portfolio,
    trade_plan,
    write_portfolio,
)
from navigator.config import QUADRANTS, AppConfig, load_config
from navigator.formatting import de, pct
from navigator.paths import ProjectPaths, project_paths
from navigator.reporting.views import View, recommendation_view, snapshot_path
from navigator.settings import apply_settings, level_variant, save_level

BASES = {"risk_parity": "Risikoparität", "equal_weight": "Gleichgewichtung"}


@dataclass
class Context:
    """Konfiguration, Pfade und geladene Ergebnisse."""

    config: AppConfig
    paths: ProjectPaths

    @property
    def demo(self) -> bool:
        return self.paths.demo

    def view(self, name: str) -> View | None:
        path = snapshot_path(self.paths.reports, name)
        return View.load(path) if path.exists() else None

    def csv(self, name: str, **kwargs: object) -> pd.DataFrame | None:
        path = self.paths.reports / name
        if not path.exists() or path.stat().st_size == 0:
            return None
        return pd.read_csv(path, **kwargs)

    def markdown(self, name: str) -> str | None:
        path = self.paths.reports / name
        return path.read_text(encoding="utf-8") if path.exists() else None


def portfolio_frame(ctx: Context) -> tuple[pd.DataFrame, str | None]:
    """Eingabetabelle „Mein Portfolio“ (alle Klassen) und gegebenenfalls eine Fehlermeldung."""
    assets = ctx.config.universe.enabled_assets()
    values = dict.fromkeys(assets, 0.0)
    error = None
    if ctx.paths.portfolio.exists():
        try:
            portfolio = read_portfolio(ctx.paths.portfolio, ctx.config)
            scale = portfolio.total or 100.0
            values |= {str(k): float(v) * scale for k, v in portfolio.weights.items()}
        except ValueError as exc:
            error = str(exc)
    names = {k: a.name for k, a in ctx.config.universe.assets.items()}
    frame = pd.DataFrame(
        {"Klasse": [names[k] for k in values], "Betrag": list(values.values())},
        index=pd.Index(list(values), name="asset"),
    )
    return frame, error


def save_portfolio(ctx: Context, frame: pd.DataFrame) -> None:
    """Speichert die Eingabetabelle als ``portfolio.csv`` im Projektordner."""
    values = {str(k): float(v) for k, v in frame["Betrag"].fillna(0.0).items()}
    portfolio_from_values(values)  # prüft, dass etwas eingetragen ist
    write_portfolio(ctx.paths.portfolio, values, ctx.config)
    refresh_report(ctx)


def refresh_report(ctx: Context) -> None:
    """Schreibt den Monatsbericht neu, wenn sich Stufe oder Portfolio geändert haben."""
    from navigator.monthly import write_monthly_report

    if snapshot_path(ctx.paths.reports, "recommend").exists():
        write_monthly_report(ctx.config, ctx.paths, None)


def parse_amounts(texts: pd.Series) -> pd.Series:
    """Beträge aus Text, deutsch oder englisch geschrieben; Fehler nennen die Eingabe."""
    out = {}
    for key, text in texts.items():
        raw = "" if text is None or pd.isna(text) else str(text)
        try:
            value = parse_number(raw)
        except ValueError:
            raise ValueError(f"„{raw}“ ist keine Zahl.") from None
        if not 0 <= value < 1e15:
            raise ValueError(f"„{raw}“ ist kein gültiger Betrag.")
        out[key] = value
    return pd.Series(out, dtype="float64")


def choose_level(ctx: Context, level: str) -> None:
    """Speichert die Stufe des Makro-Einflusses und schreibt den Monatsbericht neu."""
    save_level(ctx.config, ctx.paths, level)
    ctx.config.base.outputs["main_variant"] = level_variant(ctx.config, level)
    refresh_report(ctx)


def action_plan(ctx: Context, rec: View, variant: str) -> TradePlan | None:
    """Umschichtungsliste zum gespeicherten Portfolio; ``None`` ohne Portfolio."""
    if not ctx.paths.portfolio.exists():
        return None
    return trade_plan(
        read_portfolio(ctx.paths.portfolio, ctx.config),
        rec.tables["targets"][variant],
        ctx.config,
        pd.Timestamp(str(rec.values["asof"])),
    )


def context_from_env() -> Context:
    """Kontext aus ``NAVIGATOR_ROOT`` und ``NAVIGATOR_DEMO`` (von ``navigator dashboard``)."""
    root = os.environ.get("NAVIGATOR_ROOT")
    demo = os.environ.get("NAVIGATOR_DEMO", "0") == "1"
    paths = project_paths(Path(root) if root else None, demo=demo)
    return Context(apply_settings(load_config(paths.config), paths), paths)


def regime_history(ctx: Context) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """Historie von Methode A (global) und Methode B samt Vergleich."""
    a = ctx.csv("regime_a_history.csv", index_col=0, parse_dates=True)
    b = ctx.csv("regime_b_history.csv", header=[0, 1], index_col=0)
    if b is not None:
        b.index = pd.to_datetime(b.index, errors="coerce")
        b = b[b.index.notna()]
    return a, b


def agreement(b_history: pd.DataFrame) -> tuple[float, pd.DataFrame]:
    """Übereinstimmungsquote und Kreuztabelle A (Zeilen) gegen B (Spalten)."""
    a = b_history[("A", "regime")]
    b = b_history[("B", "regime")]
    both = pd.DataFrame({"A": a, "B": b}).dropna()
    rate = float((both["A"] == both["B"]).mean()) if len(both) else float("nan")
    table = pd.crosstab(both["A"], both["B"]).reindex(
        index=list(QUADRANTS), columns=[*QUADRANTS, "financial_stress"], fill_value=0
    )
    return rate, table.loc[:, (table != 0).any()]


def scenario(
    ctx: Context,
    method_overlay_strength: float,
    base_method: str,
    tracking_error: float,
    base_currency: str,
    simulations: int = 0,
) -> View:
    """Rechnet eine Empfehlung mit geänderten Einstellungen; die Konfiguration bleibt unberührt.

    Das Ergebnis trägt das Kennzeichen „Szenario“ (9.4).
    """
    from navigator.allocation.recommend import load_and_recommend

    config = ctx.config.model_copy(deep=True)
    config.debt_cycle.overlay_strength = method_overlay_strength
    target = config.base.outputs["target_weights"]
    target["tracking_error_max"] = tracking_error
    config.currency.base = base_currency
    rec = load_and_recommend(config, ctx.paths, None, True, None, simulations, base_method)
    label = (
        f"Stärke des Schuldenzyklus {de(method_overlay_strength, 2)}, "
        f"Basis {BASES[base_method]}, Tracking Error höchstens {pct(tracking_error)}, "
        f"Währung {base_currency}"
    )
    return recommendation_view(rec, config, scenario=label)
