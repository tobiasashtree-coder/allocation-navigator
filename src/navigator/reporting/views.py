"""Gemeinsame Ansichten für Kommandozeile, Bericht und Dashboard (Spezifikation 9).

Eine Empfehlung bzw. ein Backtest wird einmal in Tabellen übersetzt (``View``). Die
Kommandozeile schreibt diese Tabellen als CSV und als Schnappschuss
(``reports/snapshot/*.json``); das Dashboard liest den Schnappschuss oder rechnet ein
Szenario über dieselbe Funktion. So zeigen beide dieselben Zahlen (Abnahme M7).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
from typing import Any

import pandas as pd

from navigator.allocation.base import WORLD, WORLD_NAME, risk_contributions, world_members
from navigator.allocation.chain import (
    CONVICTION_NOTE,
    NEUTRAL,
    QUADRANT_LABELS,
    expectation_matrix,
    situation_text,
    tilt_limits,
)
from navigator.allocation.influence import levels, split_level
from navigator.allocation.recommend import (
    BASE_ONLY,
    Recommendation,
    assumption_check,
    assumption_text,
)
from navigator.config import AppConfig
from navigator.formatting import de, pct, pp
from navigator.paths import write_atomic
from navigator.settings import profile_text

log = logging.getLogger(__name__)
SNAPSHOT_DIR = "snapshot"
REFERENCE_DATE = "30.12.2026"
DEFAULT_PROFILE = "ausgeglichen"
REFERENCE_PROFILES: dict[str, dict[str, dict[str, float]]] = {
    "gesamt": {
        "defensiv": {
            "Rendite p. a.": 0.062,
            "Vorsprung vor Geldmarkt": 0.022,
            "Volatilität": 0.036,
            "Größter Verlust": -0.057,
            "Schlechteste 12 M.": -0.057,
            "Längste Durststrecke (Monate)": 26.0,
            "Vorsprung ohne Bitcoin": 0.019,
        },
        "ausgeglichen": {
            "Rendite p. a.": 0.074,
            "Vorsprung vor Geldmarkt": 0.034,
            "Volatilität": 0.057,
            "Größter Verlust": -0.099,
            "Schlechteste 12 M.": -0.093,
            "Längste Durststrecke (Monate)": 26.0,
            "Vorsprung ohne Bitcoin": 0.031,
        },
        "wachstum": {
            "Rendite p. a.": 0.081,
            "Vorsprung vor Geldmarkt": 0.041,
            "Volatilität": 0.085,
            "Größter Verlust": -0.23,
            "Schlechteste 12 M.": -0.19,
            "Längste Durststrecke (Monate)": 55.0,
            "Vorsprung ohne Bitcoin": 0.038,
        },
        "offensiv": {
            "Rendite p. a.": 0.084,
            "Vorsprung vor Geldmarkt": 0.045,
            "Volatilität": 0.118,
            "Größter Verlust": -0.376,
            "Schlechteste 12 M.": -0.276,
            "Längste Durststrecke (Monate)": 73.0,
            "Vorsprung ohne Bitcoin": 0.043,
        },
    },
    "ab 2008": {
        "defensiv": {
            "Rendite p. a.": 0.04,
            "Vorsprung vor Geldmarkt": 0.033,
            "Volatilität": 0.035,
            "Größter Verlust": -0.057,
            "Schlechteste 12 M.": -0.057,
            "Längste Durststrecke (Monate)": 26.0,
            "Rendite nach Inflation": 0.019,
            "Vorsprung ohne Bitcoin": 0.025,
        },
        "ausgeglichen": {
            "Rendite p. a.": 0.058,
            "Vorsprung vor Geldmarkt": 0.05,
            "Volatilität": 0.055,
            "Größter Verlust": -0.099,
            "Schlechteste 12 M.": -0.082,
            "Längste Durststrecke (Monate)": 26.0,
            "Rendite nach Inflation": 0.036,
            "Vorsprung ohne Bitcoin": 0.041,
        },
        "wachstum": {
            "Rendite p. a.": 0.075,
            "Vorsprung vor Geldmarkt": 0.068,
            "Volatilität": 0.076,
            "Größter Verlust": -0.205,
            "Schlechteste 12 M.": -0.182,
            "Längste Durststrecke (Monate)": 26.0,
            "Rendite nach Inflation": 0.053,
            "Vorsprung ohne Bitcoin": 0.059,
        },
        "offensiv": {
            "Rendite p. a.": 0.086,
            "Vorsprung vor Geldmarkt": 0.078,
            "Volatilität": 0.102,
            "Größter Verlust": -0.324,
            "Schlechteste 12 M.": -0.276,
            "Längste Durststrecke (Monate)": 34.0,
            "Rendite nach Inflation": 0.063,
            "Vorsprung ohne Bitcoin": 0.073,
        },
    },
}
START_YEAR = 1973
"""Beginn von Backtest und Zufallstest."""
REFERENCE_P = {"zurueckhaltend": 0.54, "ausgewogen": 0.54, "stark": 0.38}
REFERENCE_GAP = {"zurueckhaltend": -0.0022, "ausgewogen": -0.0040, "stark": -0.0047}
"""Rendite seit 2008 gegenüber der Basis und p-Werte mit echten Daten,
siehe ``docs/checkpoints/Signale-2026-12-29.md``."""
REFERENCE_SPLITS = {"risiko": 0.058, "markt": 0.061, "einfach": 0.058, "kompakt": 0.052}
"""Rendite pro Jahr der Basis seit 2008 je Umsetzung, Profil Ausgeglichen."""
REFERENCE_BITCOIN = (0.058, 0.048)
"""Rendite der Basis seit 2008 mit und ohne Bitcoin."""
REFERENCE_DOUBLES = ((0.058, 0.90), (0.055, 0.88))
"""Basis und „doppelte Klassen hälftig“ seit 2008: Rendite und Sharpe Ratio (E-202)."""

REFERENCE_BACKTEST = {
    "Basis ohne Anpassung": (0.058, -0.099, 0.055),
    "Basis ohne Bitcoin": (0.048, -0.099, 0.052),
    "Mit Makro-Anpassung": (0.056, -0.096, 0.055),
    "60/40 (EUR)": (0.070, -0.261, 0.087),
}
"""Rendite, größter Rückgang und Schwankung seit 2008 aus demselben Lauf."""
CHAIN_VERSION = 11
"""Version von Kette und Signalen; ältere Schnappschüsse sind nicht vergleichbar (E-90, E-123)."""


@dataclass
class View:
    """Tabellen und Kennwerte einer Auswertung."""

    kind: str
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    values: dict[str, Any] = field(default_factory=dict)

    @property
    def current(self) -> bool:
        """Stammt der Schnappschuss aus der heutigen Fassung der Empfehlungskette?"""
        if self.kind == "recommend" and "profile" not in self.values:
            return False  # vor den Anlegerprofilen (E-116)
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
        write_atomic(path, json.dumps(payload, ensure_ascii=False))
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


def load_view(path: Path) -> View | None:
    """Schnappschuss oder ``None``, wenn er fehlt oder beschädigt ist."""
    if not path.exists():
        return None
    try:
        return View.load(path)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.warning("%s ist beschädigt und wird übergangen (%s)", path.name, exc)
        return None


def snapshot_path(reports: Path, name: str) -> Path:
    """Pfad eines Schnappschusses im Berichtsordner."""
    return reports / SNAPSHOT_DIR / f"{name}.json"


def recommendation_view(rec: Recommendation, config: AppConfig, scenario: str = "") -> View:
    """Alle Tabellen einer Empfehlung."""
    names = {k: a.name for k, a in config.universe.assets.items()}
    tables: dict[str, pd.DataFrame] = {}
    variants = rec.variants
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
    tables["level_probs"] = pd.DataFrame(
        {k: v.probs for k, v in variants.items() if split_level(k)[1]}
    ).rename(index=QUADRANT_LABELS)
    tables["probs"] = pd.DataFrame(rec.probs).rename(index=QUADRANT_LABELS).rename_axis("Umfeld")
    rc = risk_contributions(rec.base.weights, rec.base.cov)
    tables["base"] = pd.DataFrame(
        {"Gewicht": rec.base.weights, "Risikobeitrag": rc.reindex(rec.base.weights.index)}
    ).rename_axis("asset")
    tables["risk"] = pd.DataFrame(
        {k: risk_contributions(v.target.weights, rec.base.cov) for k, v in variants.items()}
    ).rename_axis("asset")
    tables["currency"] = rec.currency.rename_axis("asset")
    if rec.base.stages is not None:
        tables["stages"] = rec.base.stages.rename_axis("asset")
    if rec.diagnosis.optimizer is not None:
        o = rec.diagnosis.optimizer
        tables["optimizer"] = pd.DataFrame(
            {"Optimierer": o.weights, "von": o.low, "bis": o.high}
        ).rename_axis("asset")
    values = {
        "chain_version": CHAIN_VERSION,
        "main": rec.main,
        "asof": str(rec.asof.date()),
        "base_currency": config.currency.base,
        "config_hash": config.config_hash,
        "situation": rec.situation,
        "confirmed": rec.confirmed,
        "signals_hash": rec.signals_hash,
        "assumption_text": assumption_text(assumption_check(rec.diagnosis)),
        "conviction": rec.conviction,
        "strength": {k: v.conviction for k, v in variants.items()},
        "situations": {
            k: "Die Makro-Anpassung ist ausgeschaltet, es gilt die Basis deines Profils."
            if k == BASE_ONLY
            else single_method_text(k, v.probs) + overlay_text(v, k)
            if k.partition("+")[0] in ("a", "b")
            else situation_text(
                v.probs if split_level(k)[1] else rec.probs.get("a"),
                rec.probs.get("b"),
                v.conviction if split_level(k)[1] else rec.conviction,
                directional=split_level(k)[1] is not None,
            )
            + overlay_text(v, k)
            + quota_text(v)
            for k, v in variants.items()
        },
        "profile_text": profile_text(config),
        "profile_mix": config.base.chosen_profile.text
        + (", danach an deine Quoten angepasst" if config.base.quotas else ""),
        "profile": config.base.profile,
        "exclude": sorted(config.base.exclude),
        "equity_split": config.base.equity_split,
        "quotas": {k: list(v) for k, v in config.base.quotas.items()},
        "cash_rate": rec.cash_rate,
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


def single_method_text(name: str, probs: pd.Series) -> str:
    """Lage, wenn nur eine Methode die Gewichte bestimmt: Einigkeit spielt dann keine Rolle."""
    method = name.partition("+")[0]
    source = "Makrodaten USA und Eurozone" if method == "a" else "Statistik, USA"
    top = str(probs.idxmax())
    value = float(probs[top])
    view = "sieht kein klares Regime; am ehesten" if value < 0.4 else "sieht vor allem"
    return (
        f"Methode {method.upper()} ({source}) {view} „{QUADRANT_LABELS.get(top, top)}“ "
        f"({pct(value, 0)}). In dieser Variante bestimmt sie die Anpassung allein und mit voller "
        "Stärke; die andere Methode zählt nicht."
    )


def group_risk(view: View, config: AppConfig, variant: str) -> pd.DataFrame:
    """Anteil am Vermögen und am Risiko je Gruppe."""
    weights = view.tables["targets"][variant].fillna(0.0)
    risk = view.tables["risk"][variant].reindex(weights.index).fillna(0.0)
    groups = [config.universe.assets[str(a)].group for a in weights.index]
    out = pd.DataFrame({"Vermögen %": weights * 100, "Risiko %": risk * 100})
    out = out.groupby(groups).sum().rename_axis("Gruppe")
    return out[out["Vermögen %"] > 5e-3].sort_values("Vermögen %", ascending=False)


def quota_text(variant: Any) -> str:
    """Satz zur Lage, wenn die Quoten einen spürbaren Teil der Anpassung verhindern (E-168)."""
    share = float(variant.target.quota_share)
    if share > 0.9:
        return ""
    if share < 0.02:
        return " Deine Quoten lassen zurzeit keine Anpassung zu."
    return f" Deine Quoten lassen davon zurzeit {pct(share, 0)} zu."


def overlay_text(variant: Any, name: str) -> str:
    """Was der Schuldenzyklus zusätzlich verschiebt; sonst leer."""
    if not name.endswith("+overlay"):
        return ""
    moved = 0.5 * float(variant.target.parts["Overlay"].abs().sum())
    return (
        f" Das gilt nur für die Makrolage. Der Schuldenzyklus verschiebt zusätzlich {pct(moved)} "
        "des Vermögens; er beruht auf der manuellen Einschätzung."
    )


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
        "levels": result.level_tests,
        "influence": result.influence,
        "profiles": result.profiles.reset_index(),
        "regimes": result.regimes.rename("regime").to_frame().rename_axis("date"),
    }
    values = {
        "placebo_p": result.placebo_p,
        "level_p": {}
        if result.level_tests.empty
        else {str(k): float(v) for k, v in result.level_tests["p-Wert"].items()},
        "chain_version": CHAIN_VERSION,
        "p_values": {k: result.p_value(k) for k in result.reference},
        "reference": result.reference,
        "deflated": result.deflated,
        "n_trials": result.n_trials,
        "profile": config.base.profile,
        "exclude": sorted(config.base.exclude),
        "quotas": {k: list(v) for k, v in config.base.quotas.items()},
        "equity_split": config.base.equity_split,
        "profile_text": profile_text(config),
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


def bundle_table(table: pd.DataFrame, config: AppConfig) -> pd.DataFrame:
    """Fasst die Aktienregionen zu einer Zeile zusammen, wenn ein Weltfonds sie abdeckt (E-142)."""
    members = [a for a in world_members(config) if a in table.index]
    if not members:
        return table
    part = table.loc[members]
    row = part.select_dtypes("number").sum().astype(object)
    gap = float(row["Abweichung Pp."])
    row["Klasse"] = WORLD_NAME
    limit = float(config.base.outputs["ampel"]["threshold_pp"])
    row["Ampel"] = "grün" if gap >= limit else "rot" if gap <= -limit else "gelb"
    row["Begründung"] = "Vier Regionen in einem Fonds: " + "; ".join(
        f"{r['Klasse']} {pct(r['Ziel %'] / 100)}"
        + (f" ({pp(r['Abweichung Pp.'] / 100)})" if part["Abweichung Pp."].any() else "")
        for _, r in part.iterrows()
    )
    out = table.drop(members)
    out.loc[WORLD] = row
    numbers = part.select_dtypes("number").columns
    out[numbers] = out[numbers].astype(float)
    return out.sort_values("Ziel %", ascending=False)


def latest_debt(history: pd.DataFrame) -> pd.DataFrame:
    """Score und Phase je Land zum jüngsten Stichtag.

    Bewusst die letzte Zeile und nicht ``groupby().last()``: Letzteres würde bei fehlenden
    Daten still den letzten vorhandenen, womöglich Jahre alten Wert zeigen (Regel 10).
    """
    return history.sort_values("date").groupby("country").tail(1).set_index("country").sort_index()


def shown_phases(history: pd.DataFrame, config: AppConfig) -> pd.DataFrame:
    """Score, Zahl der Bestandteile und Phase je Land; zu wenige Messwerte ergeben keine Phase."""
    last = latest_debt(history)
    count = last["components"].fillna(0).astype(int) if "components" in last else 0
    out = pd.DataFrame({"score": last["score"], "components": count})
    phase = last["phase"] if "phase" in last else pd.Series(None, index=last.index, dtype=object)
    enough = out["components"] >= config.debt_cycle.score.min_components_phase
    out["phase"] = phase.where(phase.notna(), "–").where(enough, "zu wenige Messwerte")
    return out


def macro_advice(backtest: View | None) -> str:
    """Klarer Rat zur Startauswahl, solange der Rückblick gegen die Anpassung spricht (E-154)."""
    own = backtest if backtest is not None and backtest.current else None
    gap = _return_gap(own, "ab", "zurueckhaltend")
    p = REFERENCE_P["zurueckhaltend"] if own is None else float(own.values["placebo_p"])
    if p < 0.05 and (gap or 0.0) > 0:
        return ""
    return (
        "Unser Rat: Wer nur nutzen will, was sich im Rückblick bewährt hat, wählt „Ohne“. Die "
        "anderen Stufen sind für Anleger, die der Makro-Idee aus eigener Überzeugung folgen."
    )


def split_returns(backtest: View | None) -> dict[str, float]:
    """Rendite der Basis seit 2008 je Umsetzung aus demselben Lauf; sonst Referenzlauf."""
    from navigator.backtest.run import BASE, BASE_SPLITS

    if backtest is None or not backtest.current:
        return dict(REFERENCE_SPLITS)
    column = backtest.tables["metrics_test"]["Rendite p. a."]
    rows = {"risiko": BASE, **BASE_SPLITS}
    if any(name not in column.index for name in rows.values()):
        return {}  # eigener Lauf mit einer anderen Umsetzung: kein Vergleich
    return {k: float(column[name]) for k, name in rows.items()}


def tested_with(backtest: View | None, config: AppConfig) -> str:
    """Hinweis, wenn Kennzahlen eine andere Auswahl zeigen als eingestellt; sonst leer (E-138)."""
    base = config.base
    own = backtest is not None and backtest.current
    values = backtest.values if own and backtest is not None else {}
    exclude, split = values.get("exclude", []), values.get("equity_split", "risiko")
    quotas = {k: list(v) for k, v in base.quotas.items()}
    same = sorted(base.exclude) == exclude and base.equity_split == split
    if same and quotas == values.get("quotas", {}):
        return ""
    text = (
        f"Die Kennzahlen gelten für „{values.get('profile_text', 'Ausgeglichen')}“ und "
        f"berücksichtigen deine Auswahl nicht („{profile_text(config)}“)."
    )
    if "bitcoin" in base.exclude and "bitcoin" not in exclude:
        with_it, without, source = *REFERENCE_BITCOIN, " (Referenzlauf)"
        column = (
            backtest.tables["metrics_test"]["Rendite p. a."]
            if own and backtest is not None
            else pd.Series(dtype=float)
        )
        if "Basis ohne Bitcoin" in column.index:
            with_it, without = (
                float(column["Basis (statisch)"]),
                float(column["Basis ohne Bitcoin"]),
            )
            source = ""
        text += (
            f" Ohne Bitcoin brachte die Basis seit 2008 {pct(without)} statt {pct(with_it)} pro "
            f"Jahr{source}"
            + ("; die gezeigten Renditen sind für dich also zu hoch." if without < with_it else ".")
        )
    return text + " Ein eigener Backtest auf der Seite „Backtest“ rechnet mit deiner Auswahl."


def _return_gap(backtest: View | None, variant: str, level: str) -> float | None:
    """Renditeabstand der Anpassung zur Basis seit 2008, eigener Backtest oder Referenz."""
    if backtest is None:
        return REFERENCE_GAP.get(level)
    table = backtest.tables["metrics_test"]
    names = {"ab": "A mit Bestätigung durch B"}
    name = names.get(variant) or next(
        (
            str(n)
            for n in table.index
            if str(n).startswith("Einfluss: ") and level in str(n).lower()
        ),
        "",
    )
    if name not in table.index or "Basis (statisch)" not in table.index:
        return None
    column = table["Rendite p. a."]
    return float(column[name] - column["Basis (statisch)"])


def evidence_text(backtest: View | None, config: AppConfig, variant: str = "ab") -> str:
    """Ein Satz dazu, ob der Mehrwert der Regime-Steuerung belegt ist (je Stufe, E-109)."""
    method = split_level(variant.partition("+")[0])[0]
    if variant == BASE_ONLY:
        own_run = backtest if backtest is not None and backtest.current else None
        lead = _return_gap(own_run, "ab", "zurueckhaltend") or 0.0
        source = "" if own_run is not None else f" (Referenzlauf vom {REFERENCE_DATE})"
        if abs(lead) < 0.0005:
            return f"Backtest: Seit 2008 machte die Makro-Anpassung keinen Unterschied{source}."
        return (
            f"Backtest: Seit 2008 brachte die Basis allein rund {de(abs(lead) * 100, 1)} "
            "Prozentpunkte "
            f"{'mehr' if lead < 0 else 'weniger'} pro Jahr als mit Makro-Anpassung{source}."
        )
    if "+" in variant or method != "ab":
        return (
            "Backtest: Für diese Variante gibt es keinen eigenen Zufallstest; ein Mehrwert ist "
            "nicht belegt."
            + (
                " Die manuelle Einschätzung des Schuldenzyklus lässt sich nicht rückrechnen."
                if "+" in variant
                else ""
            )
        )
    known = levels(config)
    level = split_level(variant)[1] or next(iter(known))
    label = known[level].label if level in known else ""
    own = None
    if backtest is not None and backtest.current:
        own = backtest.values.get("level_p", {}).get(label)
        if own is None and level == next(iter(known)):
            own = backtest.values["placebo_p"]
    p = float(REFERENCE_P.get(level, float("nan")) if own is None else own)
    source = f"Referenzlauf vom {REFERENCE_DATE}, " if own is None else ""
    tested = DEFAULT_PROFILE if own is None or backtest is None else backtest.values.get("profile")
    if tested != config.base.profile and tested in config.base.profiles:
        source += f"geprüft mit dem Profil {config.base.profiles[str(tested)].label}, "
    gap = _return_gap(backtest if own is not None else None, variant, level)
    since = (
        ""
        if gap is None or abs(gap) < 0.0005
        else f" Seit 2008 brachte sie rund {de(abs(gap) * 100, 1)} Prozentpunkte "
        f"{'mehr' if gap > 0 else 'weniger'} Rendite pro Jahr als die Basis."
    )
    if p < 0.05:
        return (
            f"Backtest: Das Timing der Anpassung war seit {START_YEAR} besser als Zufall "
            f"({source}p-Wert {de(p, 2)})." + since
        )
    return (
        "Backtest: Ein Mehrwert der Makro-Anpassung gegenüber der Basis ist statistisch nicht "
        f"belegt (Zufallstest seit {START_YEAR}: {source}p-Wert {de(p, 2)}; belegt wäre unter "
        "0,05)." + since
    )


def profile_statistics_table(backtest: View | None, period: str = "gesamt") -> pd.DataFrame:
    """Kennzahlen je Anlegerprofil: eigener Backtest, sonst Referenzlauf."""
    if backtest is not None and backtest.current and "profiles" in backtest.tables:
        table = backtest.tables["profiles"]
        part = table[(table["Strategie"] == "Basis (statisch)") & (table["Zeitraum"] == period)]
        return part.set_index("Profil").drop(columns=["Strategie", "Zeitraum"])
    return pd.DataFrame.from_dict(REFERENCE_PROFILES[period], orient="index")


def headline(view: View, variant: str, config: AppConfig) -> str:
    """Die Empfehlung in einem Satz: was mehr, was weniger als in der Basis."""
    if variant == BASE_ONLY:
        return "Die Basis halten"
    table = bundle_table(allocation_table(view, variant), config)
    active = table["Abweichung Pp."].round(1)
    up = table.loc[active[active >= 1.0].sort_values(ascending=False).index, "Klasse"]
    down = table.loc[active[active <= -1.0].sort_values().index, "Klasse"]
    if up.empty and down.empty:
        return "Nahe an der Basis bleiben"
    parts = []
    if len(up):
        parts.append("Mehr " + _join(list(up)[:3]))
    if len(down):
        parts.append(("weniger " if parts else "Weniger ") + _join(list(down)[:3]))
    return ", ".join(parts)


def _join(names: list[str]) -> str:
    short = [n.split(" (")[0] for n in names]
    return short[0] if len(short) == 1 else ", ".join(short[:-1]) + " und " + short[-1]


@dataclass(frozen=True)
class Derivation:
    """Rechenweg vom Umfeld zum Zielgewicht einer Klasse (Anteile als Dezimalzahl)."""

    table: pd.DataFrame  # je Umfeld: Wahrscheinlichkeit, Abstand zu 25 %, Annahme, Beitrag
    signal: float
    limit: float
    strength: float
    scale: float
    raw: float  # Anpassung vor dem Ausgleich
    tilt: float  # Anpassung nach dem Ausgleich
    base: float
    overlay: float
    target: float


def variant_probabilities(view: View, variant: str) -> pd.Series:
    """Wahrscheinlichkeiten, mit denen die Variante rechnet (Index: Namen der Umfelder)."""
    method, level = split_level(variant.partition("+")[0])
    if level:
        return view.tables["level_probs"][variant]
    probs = view.tables["probs"]
    return probs["b" if method == "b" or "a" not in probs.columns else "a"]


def confirmed_text(view: View) -> str:
    """Bestätigtes Umfeld der Methode A neben den Wahrscheinlichkeiten; leer in alten Ständen."""
    label = str(view.values.get("confirmed") or "")
    if not label:
        return ""
    return (
        f"Bestätigtes Umfeld nach Methode A: „{label}“. Ein Wechsel gilt erst als bestätigt, "
        "wenn er "
        "anhält; das zurzeit wahrscheinlichste Umfeld kann ein anderes sein. Für die Gewichte "
        "zählen "
        "die Wahrscheinlichkeiten."
    )


def strength_text(view: View, variant: str) -> str:
    """Ein Satz zur Stärke der Anpassung; die Bedeutung hängt von der Stufe ab."""
    strength = float(view.values["strength"][variant])
    if variant == BASE_ONLY:
        return "Die Makro-Anpassung ist ausgeschaltet."
    if split_level(variant.partition("+")[0])[1]:
        return (
            f"Stärke der Anpassung: {de(strength * 100, 0)} %. Verglichen werden die Anlagen, die "
            "beide Methoden bevorzugen (100 % heißt dieselben, 50 % kein Zusammenhang), und ihre "
            f"Wahrscheinlichkeiten; es zählt der höhere Wert, bei "
            f"entgegengesetzten Richtungen der kleinere. {CONVICTION_NOTE}"
        )
    return (
        "Überzeugung (Einigkeit von A und B): "
        f"{de(view.values['conviction'], 2)} von 1. Es zählt der kleinere Wert aus Ähnlichkeit der "
        f"Wahrscheinlichkeiten und gemeinsamer Richtung. {CONVICTION_NOTE}"
    )


def derivation(view: View, config: AppConfig, variant: str, asset: str) -> Derivation:
    """Rechnet den Weg zum Zielgewicht nach: Signal, Grenze, Stärke, Ausgleich."""
    parts = view.tables[f"parts:{variant}"].loc[asset]
    probs = variant_probabilities(view, variant)
    probs = probs / probs.sum()
    regions = world_members(config)
    group = regions if asset in regions else [asset]  # ein Weltfonds hat eine Erwartung
    views = dict(zip(QUADRANT_LABELS, expectation_matrix(config, group)[0], strict=True))
    table = pd.DataFrame(
        {
            "Umfeld": list(QUADRANT_LABELS.values()),
            "Wahrscheinlichkeit %": [float(probs[n]) * 100 for n in QUADRANT_LABELS.values()],
            "Abstand zu 25 %": [
                (float(probs[n]) - NEUTRAL) * 100 for n in QUADRANT_LABELS.values()
            ],
            "Annahme": [float(views.get(q, 0)) for q in QUADRANT_LABELS],
        }
    )
    table["Beitrag zum Signal"] = table["Annahme"] * table["Abstand zu 25 %"] / 100
    level = split_level(variant.partition("+")[0])[1]
    scale = float(config.base.outputs["tilts"].get("scale", 1.0))
    scale *= levels(config)[level].scale if level else 1.0
    limit = float(tilt_limits(config, [asset])[0])
    strength = float(view.values["strength"][variant])
    signal = float(table["Beitrag zum Signal"].sum())
    return Derivation(
        table=table,
        signal=signal,
        limit=limit,
        strength=strength,
        scale=scale,
        raw=scale * strength * signal / 2.0 * limit,
        tilt=float(parts["Regime"]),
        base=float(parts["Basis"]),
        overlay=float(parts["Overlay"]),
        target=float(parts["Ziel"]),
    )
