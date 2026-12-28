"""Gemeinsame Ansichten für Kommandozeile, Bericht und Dashboard (Spezifikation 9).

Eine Empfehlung bzw. ein Backtest wird einmal in Tabellen übersetzt (``View``). Die
Kommandozeile schreibt diese Tabellen als CSV und als Schnappschuss
(``reports/snapshot/*.json``); das Dashboard liest den Schnappschuss oder rechnet ein
Szenario über dieselbe Funktion. So zeigen beide dieselben Zahlen (Abnahme M7).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
from typing import Any

import pandas as pd

from navigator.allocation.base import risk_contributions
from navigator.allocation.chain import QUADRANT_LABELS
from navigator.allocation.recommend import Recommendation
from navigator.config import AppConfig
from navigator.formatting import de

SNAPSHOT_DIR = "snapshot"
REFERENCE_BACKTEST = ("28.12.2026", 0.68)
"""Ergebnis mit echten Daten, siehe ``docs/checkpoints/Umbau-2026-12-28.md``."""
CHAIN_VERSION = 2
"""Version der Empfehlungskette; ältere Schnappschüsse sind nicht vergleichbar (E-90)."""


@dataclass
class View:
    """Tabellen und Kennwerte einer Auswertung."""

    kind: str
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    values: dict[str, Any] = field(default_factory=dict)

    @property
    def current(self) -> bool:
        """Stammt der Schnappschuss aus der heutigen Fassung der Empfehlungskette?"""
        return int(self.values.get("chain_version", 1)) == CHAIN_VERSION

    def save(self, path: Path) -> Path:
        """Schreibt den Schnappschuss als JSON."""
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "kind": self.kind,
            "values": self.values,
            "tables": {
                k: v.to_json(orient="split", double_precision=15, date_format="iso")
                for k, v in self.tables.items()
            },
        }
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> View:
        """Liest einen Schnappschuss."""
        payload = json.loads(path.read_text(encoding="utf-8"))
        tables = {
            k: pd.read_json(StringIO(v), orient="split", precise_float=True)
            for k, v in payload["tables"].items()
        }
        return cls(payload["kind"], tables, payload["values"])


def snapshot_path(reports: Path, name: str) -> Path:
    """Pfad eines Schnappschusses im Berichtsordner."""
    return reports / SNAPSHOT_DIR / f"{name}.json"


def recommendation_view(rec: Recommendation, config: AppConfig, scenario: str = "") -> View:
    """Alle Tabellen einer Empfehlung."""
    names = {k: a.name for k, a in config.universe.assets.items()}
    tables: dict[str, pd.DataFrame] = {}
    targets = pd.DataFrame({k: v.target.weights for k, v in rec.variants.items()})
    targets["base"] = rec.variants[rec.main].target.parts["Basis"]
    tables["targets"] = targets.rename_axis("asset")
    for key, v in rec.variants.items():
        parts = v.target.parts
        tables[f"detail:{key}"] = pd.DataFrame(
            {
                "Klasse": [names.get(str(a), str(a)) for a in parts.index],
                "Ampel": [v.light_text(str(a)) for a in parts.index],
                "Begründung": v.reasons.reindex(parts.index).to_numpy(),
                "Basis": parts["Basis"],
                "Overlay": parts["Overlay"],
                "Regime": parts["Regime"],
                "Ziel": parts["Ziel"],
            },
            index=parts.index,
        )
        tables[f"parts:{key}"] = parts
    tables["probs"] = pd.DataFrame(rec.probs).rename(index=QUADRANT_LABELS).rename_axis("Umfeld")
    rc = risk_contributions(rec.base.weights, rec.base.cov)
    tables["base"] = pd.DataFrame(
        {"Gewicht": rec.base.weights, "Risikobeitrag": rc.reindex(rec.base.weights.index)}
    ).rename_axis("asset")
    tables["currency"] = rec.currency.rename_axis("asset")
    if rec.diagnosis.optimizer is not None:
        o = rec.diagnosis.optimizer
        tables["optimizer"] = pd.DataFrame(
            {"Optimierer": o.weights, "von": o.low, "bis": o.high}
        ).rename_axis("asset")
    variants = rec.variants
    values = {
        "chain_version": CHAIN_VERSION,
        "main": rec.main,
        "asof": str(rec.asof.date()),
        "base_currency": config.currency.base,
        "config_hash": config.config_hash,
        "situation": rec.situation,
        "conviction": rec.conviction,
        "base_volatility": rec.base.volatility(),
        "currency_risk": rec.currency_risk,
        "exposure": rec.exposure,
        "checks": {k: v.target.checks for k, v in variants.items()},
        "tracking_error": {k: v.target.tracking_error for k, v in variants.items()},
        "volatility": {k: v.target.volatility for k, v in variants.items()},
        "active_share": {k: 0.5 * float(v.target.active.abs().sum()) for k, v in variants.items()},
        "target_notes": {k: v.target.notes for k, v in variants.items()},
        "notes": rec.notes,
        "scenario": scenario,
    }
    return View("recommend", tables, values)


def backtest_view(result: Any, config: AppConfig) -> View:
    """Tabellen eines Backtests: Monatsrenditen je Strategie, Kennzahlen, Placebo."""
    from navigator.backtest.run import _period_table

    returns = pd.DataFrame({k: s.returns for k, s in result.strategies.items()})
    p = config.backtest.periods
    tables = {
        "returns": returns.rename_axis("date"),
        "metrics_test": _period_table(result, str(p.get("test_start", "2008-01")), None),
        "metrics_dev": _period_table(result, None, str(p.get("development_end", "2007-12"))),
        "metrics_all": _period_table(result, None, None),
        "sensitivity": result.sensitivity,
        "placebo": result.placebo,
        "regimes": result.regimes.rename("regime").to_frame().rename_axis("date"),
    }
    values = {
        "placebo_p": result.placebo_p,
        "chain_version": CHAIN_VERSION,
        "p_values": {k: result.p_value(k) for k in result.reference},
        "reference": result.reference,
        "deflated": result.deflated,
        "n_trials": result.n_trials,
        "start": str(result.start.date()),
        "config_hash": config.config_hash,
    }
    return View("backtest", tables, values)


def allocation_table(view: View, variant: str, amount: float | None = None) -> pd.DataFrame:
    """Empfohlene Gewichtung je Klasse zum Stichtag, absteigend; optional als Betrag.

    Gleiche Zahlen wie ``recommend_targets.csv`` (Spalte ``variant``).
    """
    detail = view.tables[f"detail:{variant}"]
    frame = pd.DataFrame(
        {
            "Klasse": detail["Klasse"],
            "Ziel %": detail["Ziel"] * 100,
            "Basis %": detail["Basis"] * 100,
            "Abweichung Pp.": (detail["Ziel"] - detail["Basis"]) * 100,
            "Ampel": detail["Ampel"],
            "Begründung": detail["Begründung"],
        },
        index=detail.index,
    ).sort_values("Ziel %", ascending=False)
    if amount is not None and amount > 0:
        frame.insert(2, "Betrag", frame["Ziel %"] / 100 * amount)
    return frame


def latest_debt(history: pd.DataFrame) -> pd.DataFrame:
    """Score und Phase je Land zum jüngsten Stichtag.

    Bewusst die letzte Zeile und nicht ``groupby().last()``: Letzteres würde bei fehlenden
    Daten still den letzten vorhandenen, womöglich Jahre alten Wert zeigen (Regel 10).
    """
    return history.sort_values("date").groupby("country").tail(1).set_index("country").sort_index()


def evidence_text(backtest: View | None) -> str:
    """Ein Satz dazu, ob der Mehrwert der Regime-Steuerung belegt ist."""
    if backtest is None or not backtest.current:
        date, p_value = REFERENCE_BACKTEST
        return (
            "Backtest: Ein Mehrwert der Regime-Steuerung gegenüber der Basis ist statistisch "
            f"nicht belegt (Referenzlauf vom {date}, p-Wert {de(p_value, 2)}; belegt wäre unter "
            "0,05). Eigene Berechnung: `navigator backtest`."
        )
    p = float(backtest.values["placebo_p"])
    if p < 0.05:
        return (
            f"Backtest: Das Timing der Regime-Steuerung war besser als Zufall (p-Wert {de(p, 2)})."
        )
    return (
        "Backtest: Ein Mehrwert der Regime-Steuerung gegenüber der Basis ist statistisch nicht "
        f"belegt (p-Wert {de(p, 2)}, belegt wäre unter 0,05)."
    )
