"""Empfehlung zum Stichtag: Hauptempfehlung und Vergleichsvarianten.

Hauptvariante ``ab``: Methode A gibt die Richtung vor, der Abgleich mit Methode B bestimmt als
Überzeugung die Größe der Abweichung (5.4; die Wahrscheinlichkeiten werden nicht gemittelt).
``a`` und ``b`` zeigen jede Methode für sich mit voller Stärke. Jede Variante gibt es auch mit
Schuldenzyklus-Overlay (``+overlay``). Schreibt ``reports/recommend_latest.md``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from navigator.allocation.base import (
    BaseAllocation,
    profile_base,
    risk_contributions,
    without_cash,
)
from navigator.allocation.chain import (
    CONVICTION_NOTE,
    QUADRANT_LABELS,
    Target,
    base_reason,
    build_target,
    expectation_matrix,
    explain,
    lights,
    situation_text,
    tilt_limits,
)
from navigator.allocation.engine import (
    OptimizerCheck,
    assumption_returns,
    black_litterman,
    historical_regime_returns,
    james_stein,
    optimizer_check,
)
from navigator.allocation.holding import holding_risk, todays_loss
from navigator.allocation.influence import (
    Level,
    agreed_strength,
    as_vector,
    combined_strength,
    level_probabilities,
    levels,
    split_level,
)
from navigator.allocation.overlay import OverlayResult
from navigator.allocation.portfolio import Portfolio, TradePlan, trade_plan
from navigator.config import QUADRANTS, AppConfig
from navigator.data.validate import markdown_table
from navigator.formatting import de, pct
from navigator.paths import ProjectPaths
from navigator.runlog import utc_now, write_run

CURRENCY_NOTE = (
    "Negativ heißt: Wechselkurse haben die Schwankung gedämpft. Der Beitrag folgt den Währungen, "
    "in denen die Anlagen stecken; Schwellenländer zählen näherungsweise wie USD, übrige "
    "Währungen zum lokalen Anteil."
)
CURRENCY_LABELS = {"EM": "Schwellenländer", "OTHER": "übrige"}


def exposure_text(exposure: dict[str, float]) -> str:
    """Ungesicherter Anteil je Währung, größter zuerst."""
    ranked = sorted(exposure.items(), key=lambda item: -item[1])
    return ", ".join(f"{CURRENCY_LABELS.get(k, k)} {pct(v)}" for k, v in ranked)


BASE_ONLY = "ohne"
"""Variante ohne Makro-Anpassung: Ziel = Basis des Anlegerprofils."""

VARIANT_LABELS = {
    "ab": "A mit Bestätigung durch B",
    "a": "nur Methode A",
    "b": "nur Methode B",
    BASE_ONLY: "Basis ohne Makro-Anpassung",
}


ARROWS = {
    ("rot", "gelb"): "↑",
    ("gelb", "grün"): "↑",
    ("rot", "grün"): "↑",
    ("grün", "gelb"): "↓",
    ("gelb", "rot"): "↓",
    ("grün", "rot"): "↓",
}


def variant_label(key: str) -> str:
    """Name einer Variante für Berichte und Dashboard."""
    method, _, overlay = key.partition("+")
    method, level = split_level(method)
    text = VARIANT_LABELS.get(method, method) + (" + Schuldenzyklus" if overlay else "")
    return text + (f", Makro-Einfluss {level}" if level else "")


def main_variant(config: AppConfig, available: Any) -> str:
    """Hauptempfehlung laut ``base.yaml`` (Standard ``ab`` ohne Overlay)."""
    wanted = str(config.base.outputs.get("main_variant", "ab"))
    keys = list(available)
    return wanted if wanted in keys else next(iter(keys))


def excess_returns(returns: pd.DataFrame) -> pd.DataFrame:
    """Monatliche Überrenditen gegenüber Cash in Basiswährung."""
    if "cash" not in returns.columns:
        return returns
    cash = returns["cash"].fillna(0.0)
    return returns.drop(columns=["cash"]).sub(cash, axis=0)


@dataclass
class Variant:
    """Eine Empfehlung (Methode, mit oder ohne Overlay)."""

    name: str
    probs: pd.Series
    conviction: float
    target: Target
    lights: pd.Series
    previous_lights: pd.Series
    reasons: pd.Series

    def light_text(self, asset: str) -> str:
        """Ampel mit Pfeil für die Veränderung zum Vormonat."""
        now = self.lights[asset]
        return f"{now} {ARROWS.get((str(self.previous_lights.get(asset)), str(now)), '')}".strip()


@dataclass
class Diagnosis:
    """Gegenproben, ohne Einfluss auf die Gewichte (``allocation/engine.py``)."""

    assumption: pd.DataFrame
    historical: pd.DataFrame
    counts: pd.DataFrame
    optimizer: OptimizerCheck | None


@dataclass
class Recommendation:
    """Alle Varianten zum Stichtag."""

    asof: pd.Timestamp
    base: BaseAllocation
    variants: dict[str, Variant]
    main: str
    conviction: float
    probs: dict[str, pd.Series]
    situation: str
    diagnosis: Diagnosis
    currency: pd.DataFrame
    currency_risk: float
    exposure: dict[str, float]
    trades: TradePlan | None = None
    signals_hash: str = ""  # Konfiguration, mit der die Signale entstanden
    confirmed: str = ""  # bestätigtes Umfeld der Methode A
    cash_rate: float = float("nan")  # Geldmarkt in Basiswährung, pro Jahr, letzte 3 Monate
    notes: list[str] = field(default_factory=list)


def currency_view(
    returns: pd.DataFrame, effect: pd.DataFrame, weights: pd.Series, config: AppConfig
) -> tuple[pd.DataFrame, float, dict[str, float]]:
    """Währungszerlegung (7.6): je Klasse Lokal- und Währungsbeitrag über 12 Monate,
    Risikoanteil der Währungen und Exposure je Währung.

    Rendite in Basiswährung = (1 + lokal) × (1 + Währung) − 1.
    """
    assets = [a for a in weights.index if a in returns.columns]
    last = returns[assets].iloc[-12:]
    fx = effect.reindex(columns=assets).reindex(last.index).fillna(0.0)
    local = (1 + last) / (1 + fx) - 1
    table = pd.DataFrame(
        {
            "Rendite 12 M. (Basis)": ((1 + last).prod() - 1) * 100,
            "davon lokal": ((1 + local).prod() - 1) * 100,
            "davon Währung": ((1 + fx).prod() - 1) * 100,
        }
    )
    window = returns[assets].iloc[-60:].fillna(0.0)
    fx_window = effect.reindex(columns=assets).reindex(window.index).fillna(0.0)
    w = weights.reindex(assets).fillna(0.0)
    port = window @ w
    port_fx = fx_window @ w
    risk = float(np.cov(port, port_fx)[0, 1] / port.var()) if port.var() > 0 else 0.0
    exposure: dict[str, float] = {}
    for asset, weight in w.items():
        spec = config.universe.assets[str(asset)]
        if spec.hedged:
            continue
        for ccy, share in spec.fx_exposure.items():
            exposure[ccy] = exposure.get(ccy, 0.0) + float(weight) * float(share)
    return table, risk, exposure


def probabilities_at(frame: pd.DataFrame, when: pd.Timestamp) -> pd.Series | None:
    """Letzter bis ``when`` bekannter Wahrscheinlichkeitsvektor (Index: Quadranten)."""
    known = frame[frame.index <= when].dropna(how="all")
    if known.empty:
        return None
    row = known.iloc[-1]
    return pd.Series({q: float(row.get(f"p_{q}", np.nan)) for q in QUADRANTS})


def conviction_at(conviction: pd.Series, when: pd.Timestamp) -> float:
    """Letzte bis ``when`` bekannte Überzeugung (0, wenn es keine gibt)."""
    known = conviction[conviction.index <= when].dropna()
    return float(known.iloc[-1]) if not known.empty else 0.0


def method_inputs(
    probs: dict[str, pd.Series | None], conviction: float
) -> dict[str, tuple[pd.Series, float]]:
    """Wahrscheinlichkeiten und Stärke je Methode (5.4): ``ab`` = A, skaliert mit Überzeugung."""
    out: dict[str, tuple[pd.Series, float]] = {}
    a, b = probs.get("a"), probs.get("b")
    if a is not None:
        out["ab"] = (a, conviction)
        out["a"] = (a, 1.0)
    if b is not None:
        out["b"] = (b, 1.0)
    return out


def level_inputs(
    config: AppConfig,
    level: Level,
    scores: pd.DataFrame,
    probs_b: pd.DataFrame,
    assets: list[str],
    when: pd.Timestamp,
) -> tuple[pd.Series, float] | None:
    """Wahrscheinlichkeiten von A und Stärke auf einer Stufe; nur Daten bis ``when``."""
    known = scores[scores.index <= when]
    k = config.regime_map.rules.logistic_k
    frame = level_probabilities(known, k, level.standardize)
    probs = probabilities_at(frame, when)
    a = as_vector(probs)
    if probs is None or a is None:
        return None
    b = as_vector(probabilities_at(probs_b, when)) if not probs_b.empty else None
    if b is None:
        return probs, 0.0
    if level.agreement == "direction":
        matrix, limits = expectation_matrix(config, assets), tilt_limits(config, assets)
        return probs, combined_strength(matrix, limits, a, b)
    return probs, agreed_strength(a, b)


def volatility_jump(
    returns: pd.DataFrame, config: AppConfig, base: BaseAllocation, method: str
) -> str:
    """Hinweis, wenn die geschätzte Schwankung der Basis plötzlich springt (E-163)."""
    try:
        before = profile_base(returns.iloc[:-1], config, method).volatility()
    except ValueError:  # Vormonat ohne genug Historie
        return ""
    now = base.volatility()
    if before <= 0 or abs(now / before - 1) < 0.25:
        return ""
    return (
        f"Die geschätzte Schwankung der Basis ist gegenüber dem Vormonat von {pct(before)} auf "
        f"{pct(now)} gesprungen. Das kann an den Märkten liegen oder an einem falschen Kurs; bitte "
        "vor dem Handeln die Seite „Daten“ ansehen."
    )


def run_recommendation(
    config: AppConfig,
    returns: pd.DataFrame,
    effect: pd.DataFrame,
    probabilities: dict[str, pd.DataFrame],
    conviction: pd.Series,
    regimes: pd.Series,
    asof: pd.Timestamp,
    overlay: OverlayResult | None,
    portfolio: Portfolio | None = None,
    simulations: int | None = None,
    base_method: str = "risk_parity",
    scores: pd.DataFrame | None = None,
) -> Recommendation:
    """Empfehlung zum Stichtag ``asof``; alle Eingaben nur bis ``asof`` (Point-in-Time).

    ``probabilities`` je Methode (``a``, ``b``) mit Spalten ``p_<Quadrant>``. ``regimes``
    (Methode A) dient nur der Gegenprobe mit der Historie. ``simulations`` steuert das
    Resampling der Diagnose (0 schaltet sie ab). ``scores`` (Methode A weltweit: growth,
    inflation) ergeben die weiteren Stufen des Makro-Einflusses (``ab@<Stufe>``, E-109).
    """
    returns = returns[returns.index <= asof]
    effect = effect[effect.index <= asof]
    base = profile_base(returns, config, base_method)
    assets = list(base.cov.index)
    notes: list[str] = []
    probs = {m: probabilities_at(f, asof) for m, f in probabilities.items()}
    for method, value in probs.items():
        if value is None:
            notes.append(f"Methode {method.upper()}: keine Wahrscheinlichkeiten bis {asof.date()}")
    conv = conviction_at(conviction, asof)
    previous_date = asof - pd.offsets.MonthEnd(1)
    before = method_inputs(
        {m: probabilities_at(f, previous_date) for m, f in probabilities.items()},
        conviction_at(conviction, previous_date),
    )
    variants: dict[str, Variant] = {}
    for method, (p, strength) in method_inputs(probs, conv).items():
        for ov in (None, overlay) if overlay is not None else (None,):
            name = method if ov is None else f"{method}+overlay"
            target = build_target(base, config, p, strength, ov)
            light = lights(target, config)
            old = pd.Series(dtype=object)
            if method in before:
                old = lights(build_target(base, config, *before[method], ov), config)
            variants[name] = Variant(
                name,
                p,
                strength,
                target,
                light,
                old,
                explain(target, light, p, config, ov, strength),
            )
    if "ab" in variants:
        p = variants["ab"].probs
        target = build_target(base, config, p, 0.0)
        light = lights(target, config)
        variants[BASE_ONLY] = Variant(
            BASE_ONLY,
            p,
            0.0,
            target,
            light,
            light,
            pd.Series(
                {str(a): base_reason(str(a), base, config) for a in target.weights.index},
                dtype=object,
            ),
        )
    if scores is not None and "ab" in variants:
        b_frame = probabilities.get("b", pd.DataFrame())
        for level in list(levels(config).values())[1:]:
            name = f"ab@{level.key}"
            now = level_inputs(config, level, scores, b_frame, assets, asof)
            if now is None:
                continue
            target = build_target(base, config, *now, None, level.scale)
            light = lights(target, config)
            then = level_inputs(config, level, scores, b_frame, assets, previous_date)
            old = pd.Series(dtype=object)
            if then is not None:
                old = lights(build_target(base, config, *then, None, level.scale), config)
            variants[name] = Variant(
                name, *now, target, light, old, explain(target, light, now[0], config, None, now[1])
            )
    if text := volatility_jump(returns, config, base, base_method):
        for item in variants.values():
            item.target.notes.append(text)
    if not variants:
        raise ValueError(f"Keine Regime-Wahrscheinlichkeiten bis {asof.date()} vorhanden.")
    main = main_variant(config, variants)
    chosen = variants[main]
    # Diagnose: Annahme gegen Historie, Black-Litterman-Optimierer mit Resampling
    excess = excess_returns(returns)[[a for a in assets if a != "cash"]]
    assets = list(excess.columns)
    hist, counts = historical_regime_returns(excess, regimes[regimes.index <= asof])
    assumption = assumption_returns(config, assets)
    sims = int(
        simulations
        if simulations is not None
        else config.base.outputs.get("diagnosis", {}).get("resampling_simulations", 200)
    )
    check = None
    if sims > 0 and main != BASE_ONLY:
        risky = without_cash(base)
        table, _ = james_stein(hist, counts, assumption, excess.var())
        p = chosen.probs / chosen.probs.sum()
        bl = black_litterman(risky, config, table[list(QUADRANTS)] @ p, chosen.conviction, None)
        check = optimizer_check(bl, risky, config, sims)
    cur_table, cur_risk, exposure = currency_view(returns, effect, chosen.target.weights, config)
    trades = None
    if portfolio is not None:
        risk = holding_risk(portfolio.weights, chosen.target.weights, returns, config)
        trades = trade_plan(portfolio, chosen.target.weights, config, asof, risk)
    return Recommendation(
        asof=asof,
        base=base,
        variants=variants,
        main=main,
        conviction=conv,
        probs={m: v for m, v in probs.items() if v is not None},
        situation=situation_text(
            chosen.probs if split_level(main)[1] else probs.get("a"),
            probs.get("b"),
            chosen.conviction if split_level(main)[1] else conv,
            directional=split_level(main)[1] is not None,
        ),
        diagnosis=Diagnosis(assumption, hist, counts, check),
        currency=cur_table,
        currency_risk=cur_risk,
        exposure=exposure,
        trades=trades,
        cash_rate=float(returns["cash"].iloc[-3:].mean() * 12)
        if "cash" in returns.columns
        else float("nan"),
        notes=notes,
    )


# --------------------------------------------------------------------- Bericht
def trades_markdown(trades: TradePlan, currency: str) -> list[str]:
    """Umschichtungsliste als Markdown."""
    lines = list(trades.violations)
    lines += [""] if lines else []
    if trades.risk is not None:
        lines += [
            (f"**{trades.risk.headline}.** " if trades.risky else "") + trades.risk.text,
            "",
        ]
    lines += [trades.message, ""]
    if trades.needed:
        t = trades.table[trades.table["Aktion"] != "–"]  # Reihenfolge der Ausführung
        shown = pd.DataFrame(
            {
                "Klasse": t["Klasse"],
                "Aktion": t["Aktion"],
                "Ist %": t["Ist"] * 100,
                "Änderung Pp.": t["Änderung"] * 100,
                "danach %": t["Neu"] * 100,
                "Ziel %": t["Ziel"] * 100,
            }
        ).set_index("Klasse")
        if "Betrag" in t:
            shown.insert(
                1,
                f"Betrag {currency}",
                [f"{v:,.0f}".replace(",", ".").replace("-", "−") for v in t["Betrag"]],
            )
        shown["Fonds (eigener oder Beispiel)"] = t["ISIN"].to_numpy()
        lines += [markdown_table(shown, "{:.1f}")]
    return lines + [f"- {n}" for n in trades.notes] + ([""] if trades.notes else [])


def assumption_check(diagnosis: Diagnosis, minimum: int = 12) -> dict[str, list[int]]:
    """Treffer und Fälle je Umfeld: Hat die Annahme dasselbe Vorzeichen wie die Historie? (E-149)

    Gezählt werden Annahmen ungleich null mit mindestens ``minimum`` Monaten Historie. Die Zahlen
    informieren nur; die Annahmen werden nicht an sie angepasst.
    """
    out = {}
    for q in QUADRANTS:
        assumed, seen = diagnosis.assumption[q], diagnosis.historical[q]
        enough = diagnosis.counts[q].reindex(assumed.index).fillna(0) >= minimum
        use = (assumed.abs() > 1e-9) & seen.reindex(assumed.index).notna() & enough
        hits = np.sign(assumed[use]) == np.sign(seen.reindex(assumed.index)[use])
        out[q] = [int(hits.sum()), int(use.sum())]
    return out


def assumption_text(check: dict[str, list[int]]) -> str:
    """Trefferquote der Annahmen in Worten; leer ohne Historie."""
    hits, cases = (sum(v[i] for v in check.values()) for i in (0, 1))
    if not cases:
        return ""
    known = {q: v for q, v in check.items() if v[1]}
    worst = min(known, key=lambda q: known[q][0] / known[q][1])
    return (
        f"In der Historie hatte die Überrendite nach dem jeweiligen Umfeld in {hits} von {cases} "
        f"Fällen das angenommene Vorzeichen, am seltensten im Umfeld „{QUADRANT_LABELS[worst]}“ "
        f"({known[worst][0]} von {known[worst][1]}). Die Annahmen tragen also nur begrenzt; "
        "auch deshalb ist ein Mehrwert der Makro-Anpassung nicht belegt. Sie werden trotzdem "
        "nicht an "
        "die Historie angepasst, weil das nur die Vergangenheit nachbilden würde."
    )


def write_report(config: AppConfig, paths: ProjectPaths, rec: Recommendation) -> tuple[Path, Path]:
    """Bericht ``reports/recommend_latest.md`` und Zielgewichte als CSV (Excel-tauglich)."""
    from navigator.settings import profile_text, variant_level

    paths.reports.mkdir(parents=True, exist_ok=True)
    names = {k: a.name for k, a in config.universe.assets.items()}
    main = rec.variants[rec.main]
    target = main.target
    order = target.weights.sort_values(ascending=False).index
    lines = ["# Empfehlung", ""]
    if paths.demo:
        lines += ["> **DEMO-DATEN.** Synthetische Reihen; keine Aussage über Märkte.", ""]
    lines += [
        f"Stichtag {rec.asof:%d.%m.%Y} · Basiswährung {config.currency.base} · erstellt "
        f"{utc_now():%d.%m.%Y %H:%M} UTC · Konfigurations-Hash `{config.config_hash[:12]}`",
        "",
        f"**Anlegerprofil:** {profile_text(config)} ({config.base.chosen_profile.text}). "
        f"**Makro-Einfluss:** {variant_level(config, rec.main)}.",
        "",
        rec.situation,
        "",
        "Das Tool setzt eine Methode um; es ist keine Anlageberatung.",
        "",
    ]
    if rec.notes:
        lines += ["> **Daten nicht vollständig aktuell.** " + " ".join(rec.notes), ""]
    lines += [f"## Zielgewichte ({variant_label(rec.main)})", ""]
    frame = pd.DataFrame(
        {
            "Klasse": [names.get(a, a) for a in order],
            "Ziel %": target.weights[order].to_numpy() * 100,
            "Basis %": target.parts["Basis"][order].to_numpy() * 100,
            "Abweichung Pp.": target.active[order].to_numpy() * 100,
            "Ampel": [main.light_text(str(a)) for a in order],
            "Begründung": main.reasons[order].to_numpy(),
        }
    ).set_index("Klasse")
    failed = [k for k, ok in target.checks.items() if not ok]
    lines += [
        markdown_table(frame, "{:.1f}"),
        "Ampel: grün ab +1, rot ab −1 Prozentpunkt Abweichung von der Basis; Pfeil = Veränderung "
        "zum Vormonat.",
        "",
        f"Geschätzte Volatilität {pct(target.volatility)} pro Jahr · Tracking Error der "
        f"Regime-Abweichung {pct(target.tracking_error, 2)} · Prüfungen: "
        + ("alle eingehalten" if not failed else "VERLETZT: " + ", ".join(failed)),
        "",
    ]
    lines += [f"- {n}" for n in target.notes]
    if rec.trades is not None:
        lines += ["## Umschichtung vom aktuellen Portfolio", ""]
        lines += trades_markdown(rec.trades, config.currency.base)
    else:
        lines += ["Aufträge zu deinem Portfolio stehen in der Übersicht und im Monatsbericht.", ""]
    parts = (target.parts.loc[order] * 100).rename(columns=QUADRANT_LABELS)
    parts.index = pd.Index([names.get(a, a) for a in order], name="Klasse")
    probs = pd.DataFrame(rec.probs).rename(
        index=QUADRANT_LABELS, columns={"a": "Methode A %", "b": "Methode B %"}
    )
    lines += [
        "## Woher jedes Gewicht kommt",
        "",
        "In Prozentpunkten: Basis + Overlay + Beiträge der vier Umfelder = Ziel, ohne Rest.",
        "",
        markdown_table(parts, "{:.2f}"),
        "## Regime-Wahrscheinlichkeiten",
        "",
        markdown_table(probs.rename_axis("Umfeld") * 100, "{:.0f}"),
        f"Überzeugung (Einigkeit von A und B): {de(rec.conviction, 2)} von 1. {CONVICTION_NOTE}",
        "",
        "## Alle Varianten (Zielgewichte %)",
        "",
    ]
    variants = pd.DataFrame(
        {variant_label(k): v.target.weights * 100 for k, v in rec.variants.items()}
    )
    variants.insert(0, "Basis", target.parts["Basis"] * 100)
    variants = variants.loc[order]
    variants.index = pd.Index([names.get(a, a) for a in order], name="Klasse")
    lines += [markdown_table(variants, "{:.1f}")]
    if any("+" in k for k in rec.variants):
        lines += [
            "Die Varianten mit Schuldenzyklus nutzen die manuelle Einschätzung aus "
            "`config/debt_cycle.yaml`. In dieser Form ist das Overlay nicht im Backtest geprüft.",
            "",
        ]
        shown = next(v for k, v in rec.variants.items() if "+" in k).target.notes
        lines += [f"- {n}" for n in shown] + ([""] if shown else [])
    rc = risk_contributions(rec.base.weights, rec.base.cov)
    base = pd.DataFrame(
        {
            "Gewicht %": rec.base.weights[order].to_numpy() * 100,
            "Risikobeitrag %": rc[order].to_numpy() * 100,
        },
        index=pd.Index([names.get(a, a) for a in order], name="Klasse"),
    )
    lines += [
        f"## Basis (Volatilität {pct(rec.base.volatility())} pro Jahr)",
        "",
        markdown_table(base, "{:.1f}"),
        f"Schrumpfung der Kovarianz (Ledoit-Wolf): {pct(rec.base.shrinkage, 0)}. Je höher, desto "
        "stärker nähert die Schätzung die Schwankungen einander an; ruhige Anlagen bekommen dann "
        "weniger Gewicht als nach ihrer beobachteten Schwankung.",
        "",
        "## Gegenproben (ohne Einfluss auf die Gewichte)",
        "",
        "**Annahme gegen Historie:** Überrendite pro Jahr je Umfeld, zuerst die Annahme, in "
        "Klammern das historische Mittel im Monat nach dem Regime.",
        "",
    ]
    d = rec.diagnosis
    risky = [a for a in order if a in d.assumption.index]  # Geldmarkt hat keine Annahme
    compare = pd.DataFrame(
        {
            QUADRANT_LABELS[q]: [
                f"{de(d.assumption.at[a, q] * 100, 1, True)} "
                f"({de(d.historical.at[a, q] * 100, 1, True)})"
                for a in risky
            ]
            for q in QUADRANTS
        },
        index=pd.Index([names.get(a, a) for a in risky], name="Klasse"),
    )
    lines += [markdown_table(compare), assumption_text(assumption_check(d)), ""]
    if d.optimizer is not None:
        o = d.optimizer
        check = pd.DataFrame(
            {
                "Ziel %": target.weights[risky].to_numpy() * 100,
                "Optimierer %": o.weights[risky].to_numpy() * 100,
                "von %": o.low[risky].to_numpy() * 100,
                "bis %": o.high[risky].to_numpy() * 100,
            },
            index=pd.Index([names.get(a, a) for a in risky], name="Klasse"),
        )
        lines += [
            "**Optimierer:** Black-Litterman mit denselben Sichten; „von/bis“ sind das 5. und "
            "95. Perzentil aus "
            f"{o.simulations} Resampling-Läufen und zeigt, wie unsicher ein Optimierer wäre.",
            "",
            markdown_table(check, "{:.1f}"),
        ]
    currency = rec.currency.reindex(order)
    currency.index = pd.Index([names.get(a, a) for a in order], name="Klasse")
    lines += [
        f"## Währungen ({config.currency.base})",
        "",
        "Ungesicherter Anteil der Zielgewichte: " + exposure_text(rec.exposure),
        "",
        f"Anteil der Wechselkurse am Portfoliorisiko (60 Monate): {pct(rec.currency_risk)}. "
        f"{CURRENCY_NOTE} "
        f"Szenario: USD ±10 % gegenüber {config.currency.base} ändert den Portfoliowert um "
        f"±{de(rec.exposure.get('USD', 0.0) * 10)} %.",
        "",
        markdown_table(currency, "{:.1f}"),
    ]
    md = paths.reports / "recommend_latest.md"
    md.write_text("\n".join(lines), encoding="utf-8")
    csv = paths.reports / "recommend_targets.csv"
    table = pd.DataFrame({k: v.target.weights for k, v in rec.variants.items()})
    table.insert(0, "basis", target.parts["Basis"])
    table.insert(0, "Klasse", [names.get(a, a) for a in table.index])
    table.rename_axis("Kürzel").to_csv(csv, sep=";", decimal=",", encoding="utf-8-sig")
    write_run(
        paths.runs,
        "recommend",
        config.config_hash,
        {"demo": paths.demo, "asof": str(rec.asof.date()), "variants": list(rec.variants)},
    )
    return md, csv


@dataclass
class Precomputed:
    """Bereits gerechnete Schritte des Monatslaufs (vermeidet doppelte Arbeit)."""

    method_a: Any = None
    comparison: Any = None
    debt: Any = None  # DebtRun


def month_end(asof: pd.Timestamp | None) -> pd.Timestamp:
    """Stichtag als Monatsende; ohne Angabe das letzte abgeschlossene Monatsende."""
    if asof is None:
        return pd.Timestamp(utc_now().date()) - pd.offsets.MonthEnd(1)
    return pd.Timestamp(asof) + pd.offsets.MonthEnd(0)


@dataclass
class RecommendInputs:
    """Alles, was die Empfehlung braucht; gespeichert, damit ein Profilwechsel sofort rechnet."""

    currency: str
    returns: pd.DataFrame
    effect: pd.DataFrame
    a: pd.DataFrame  # growth, inflation, regime, p_<Quadrant>
    b: pd.DataFrame  # p_<Quadrant>
    conviction: pd.Series
    measured: dict[str, str | None]
    debt_scores: dict[str, float]
    notes: list[str] = field(default_factory=list)  # Hinweise zur Aktualität der Daten
    config_hash: str = ""  # Konfiguration beim Laden der Daten
    private: bool = True  # mit Quellen gerechnet, die nur private Nutzung erlauben

    TABLES = ("returns", "effect", "a", "b")

    def save(self, folder: Path) -> None:
        """Schreibt die Eingaben als Parquet und JSON; erst vollständig, dann sichtbar."""
        folder.mkdir(parents=True, exist_ok=True)
        meta = folder / "meta.json"
        meta.unlink(missing_ok=True)
        for name in self.TABLES:
            getattr(self, name).to_parquet(folder / f"{name}.parquet")
        self.conviction.rename("conviction").to_frame().to_parquet(folder / "conviction.parquet")
        state = {
            "currency": self.currency,
            "measured": self.measured,
            "debt_scores": {k: v for k, v in self.debt_scores.items() if not np.isnan(v)},
            "notes": self.notes,
            "config_hash": self.config_hash,
            "private": self.private,
        }
        meta.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, folder: Path) -> RecommendInputs | None:
        """Liest gespeicherte Eingaben; ``None``, wenn sie fehlen oder unlesbar sind."""
        try:
            state = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
            tables = {n: pd.read_parquet(folder / f"{n}.parquet") for n in cls.TABLES}
            conviction = pd.read_parquet(folder / "conviction.parquet")["conviction"]
        except (OSError, ValueError, KeyError):
            return None
        return cls(
            state["currency"],
            **tables,
            conviction=conviction,
            measured=state["measured"],
            debt_scores=state["debt_scores"],
            notes=state["notes"],
            config_hash=str(state.get("config_hash", "")),
            private=bool(state.get("private", True)),
        )


def private_result(config: AppConfig, paths: ProjectPaths) -> bool:
    """Gewerbliche Nutzung, aber das gespeicherte Ergebnis beruht noch auf privaten Quellen?"""
    if not config.sources.private_blocked()[0]:
        return False
    inputs = RecommendInputs.load(inputs_folder(paths))
    return inputs is not None and inputs.private


def inputs_broken(paths: ProjectPaths) -> bool:
    """Sind gespeicherte Eingaben vorhanden, aber nicht lesbar? Dann fehlt jede Risikoprüfung."""
    folder = inputs_folder(paths)
    return folder.exists() and RecommendInputs.load(folder) is None


def inputs_folder(paths: ProjectPaths) -> Path:
    """Ablage der Eingaben des letzten Laufs."""
    return paths.reports / "snapshot" / "inputs"


def gather_inputs(
    config: AppConfig, paths: ProjectPaths, end: pd.Timestamp, ready: Precomputed | None = None
) -> RecommendInputs:
    """Lädt und rechnet Universum, Methoden A und B und den Schuldenzyklus bis ``end``."""
    from navigator.data.pipeline import make_cache, make_providers
    from navigator.data.pit import PitStore
    from navigator.data.universe import SeriesLoader, UniverseBuilder
    from navigator.regimes import method_b
    from navigator.regimes.method_a import load_and_run
    from navigator.reporting.debt import run_debt

    ready = ready or Precomputed()
    loader = SeriesLoader(make_cache(config, paths), make_providers(config, paths))
    universe = UniverseBuilder(config, loader).build(config.currency.base, end)
    result_a = ready.method_a or load_and_run(config, paths, "1960-01", end)
    cmp = ready.comparison or method_b.run_comparison(
        config, PitStore(paths.pit), result_a.dates, result_a
    )
    debt = ready.debt or run_debt(config, paths, end, with_overlay=False)
    regimes = result_a.regimes[method_b.COMPARE_REGION]
    columns = ["growth", "inflation", "regime", *(f"p_{q}" for q in QUADRANTS)]
    return RecommendInputs(
        config.currency.base,
        universe.returns,
        universe.currency_effect,
        regimes[columns],
        cmp.b.probs.rename(columns={q: f"p_{q}" for q in QUADRANTS})[[f"p_{q}" for q in QUADRANTS]],
        cmp.conviction,
        debt.measured(),
        debt.scores(),
        indicator_notes(config, result_a.scores.z, end),
        config.config_hash,
        private=not config.sources.private_blocked()[0],
    )


def in_currency(
    inputs: RecommendInputs, config: AppConfig, paths: ProjectPaths, end: pd.Timestamp
) -> RecommendInputs:
    """Dieselbe Lage in einer anderen Basiswährung: Nur die Renditen werden neu gebaut."""
    from navigator.data.pipeline import make_cache, make_providers
    from navigator.data.universe import SeriesLoader, UniverseBuilder

    loader = SeriesLoader(make_cache(config, paths), make_providers(config, paths))
    universe = UniverseBuilder(config, loader).build(config.currency.base, end)
    return replace(
        inputs,
        currency=config.currency.base,
        returns=universe.returns,
        effect=universe.currency_effect,
    )


MAX_STALE_MONTHS = 3
"""Älter dürfen Kurse und Umfelddaten für eine Empfehlung nicht sein (E-131)."""


def _age(last: pd.Timestamp, end: pd.Timestamp) -> int:
    return (end.year - last.year) * 12 + end.month - last.month


def profile_losses(
    config: AppConfig,
    returns: pd.DataFrame,
    asof: pd.Timestamp,
    split: str | None = None,
    exclude: list[str] | None = None,
) -> dict[str, float]:
    """Je Profil der größte Rückgang der heutigen Basisgewichte; leer ohne Berechnung."""
    out = {}
    for key in config.base.profiles:
        own = config.model_copy(deep=True)
        own.base.profile = key
        own.base.equity_split = split or config.base.equity_split  # type: ignore[assignment]
        own.base.exclude = config.base.exclude if exclude is None else exclude
        try:
            known, _ = current_returns(returns, own, asof)
            weights = profile_base(known, own).weights
        except ValueError:
            continue
        out[key] = todays_loss(weights, returns[returns.index <= asof])
    return out


def current_returns(
    returns: pd.DataFrame, config: AppConfig, end: pd.Timestamp
) -> tuple[pd.DataFrame, list[str]]:
    """Renditen bis zum letzten Monat, für den jede verlangte Klasse einen Wert hat (E-131).

    Fehlt einer Klasse der jüngste Monat, darf sie nicht still aus der Aufteilung fallen. Bis zu
    ``MAX_STALE_MONTHS`` Monate rechnet die Basis für alle Klassen mit dem letzten gemeinsamen
    Monat, mit Hinweis. Fehlt mehr, gibt es keine Empfehlung.
    """
    known = returns[returns.index <= end]
    wanted = [a for a in config.universe.enabled_assets() if a not in config.base.exclude]
    name = {a: config.universe.assets[a].name for a in wanted}
    window = int(config.base.covariance.get("window_months", 60))
    late, broken, young = {}, [], []
    for asset in wanted:
        series = known[asset] if asset in known.columns else pd.Series(dtype="float64")
        first, last = series.first_valid_index(), series.last_valid_index()
        if last is None or _age(last, end) > MAX_STALE_MONTHS:
            broken.append(name[asset] + ("" if last is None else f" (seit {last:%m/%Y})"))
            continue
        if last < end:
            late[asset] = last
        if _age(first, last) + 1 < window:
            young.append(name[asset])
        elif series.loc[:last].iloc[-window:].isna().any():
            broken.append(f"{name[asset]} (Lücke in den letzten {window} Monaten)")
    if broken:
        raise ValueError(
            "Für diese Anlagen fehlen aktuelle Kurse: " + ", ".join(broken) + ". Ohne sie wäre "
            "jede Aufteilung falsch. Bitte die Daten später neu laden oder die Anlagen unter "
            "„Mein Profil“ ausschließen."
        )
    notes = []
    if young:
        notes.append(
            f"Noch keine {window} Monate Kurse, deshalb ohne Gewicht: " + ", ".join(young) + "."
        )
    if late:
        oldest = min(late.values())
        notes.append(
            "Kurse für "
            + ", ".join(f"{name[a]} (bis {t:%m/%Y})" for a, t in late.items())
            + f" sind nicht aktuell. Die Risiken aller Anlagen beruhen deshalb auf Daten bis "
            f"{oldest:%m/%Y}."
        )
        known = known[known.index <= oldest]
    return known, notes


def regime_notes(inputs: RecommendInputs, end: pd.Timestamp) -> list[str]:
    """Hinweise auf veraltete Umfelddaten; zu alte brechen die Empfehlung ab (E-131)."""
    notes = []
    for label, frame in (("A", inputs.a), ("B", inputs.b)):
        columns = [f"p_{q}" for q in QUADRANTS]
        valid = frame.loc[frame.index <= end, columns].dropna()
        last = None if valid.empty else valid.index[-1]
        if last is None or _age(last, end) > MAX_STALE_MONTHS:
            raise ValueError(
                f"Methode {label} hat keine aktuellen Umfelddaten"
                + ("" if last is None else f" (letzter Stand {last:%m/%Y})")
                + ". Bitte die Daten neu laden."
            )
        if last < end:
            notes.append(f"Methode {label}: Umfelddaten nur bis {last:%m/%Y}.")
    return notes


def indicator_notes(config: AppConfig, z: pd.DataFrame, end: pd.Timestamp) -> list[str]:
    """Welche Indikatoren der Methode A zum Stichtag fehlen; die übrigen zählen dann mehr."""
    known = z[z.index <= end]
    used = [
        k
        for k in z.columns
        if config.indicators.indicators[k].axis in ("growth", "inflation")
        and known[k].notna().any()
    ]
    missing = [k for k in used if known.empty or pd.isna(known[k].iloc[-1])]
    if not missing:
        return []
    names = [config.indicators.indicators[k].name.split(" (")[0] for k in missing]
    return [f"Methode A ohne aktuelle Werte für: {', '.join(names)}. Die übrigen zählen mehr."]


def recommend_from(
    inputs: RecommendInputs,
    config: AppConfig,
    end: pd.Timestamp,
    with_overlay: bool = True,
    portfolio: Portfolio | None = None,
    simulations: int | None = None,
    base_method: str = "risk_parity",
) -> Recommendation:
    """Empfehlung aus fertigen Eingaben; nur Daten bis ``end``."""
    from navigator.allocation.overlay import apply_overlay

    known, notes = current_returns(inputs.returns, config, end)
    notes += regime_notes(inputs, end) + inputs.notes
    overlay = None
    if with_overlay:
        base = profile_base(known, config, base_method)
        overlay = apply_overlay(base.weights, config, inputs.measured, inputs.debt_scores)
    rec = run_recommendation(
        config,
        known,
        inputs.effect,
        {"a": inputs.a[[f"p_{q}" for q in QUADRANTS]], "b": inputs.b},
        inputs.conviction,
        inputs.a["regime"],
        end,
        overlay,
        portfolio,
        simulations,
        base_method,
        inputs.a[["growth", "inflation"]],
    )
    rec.notes += notes
    rec.signals_hash = inputs.config_hash
    confirmed = inputs.a["regime"].loc[:end].dropna()
    rec.confirmed = QUADRANT_LABELS.get(str(confirmed.iloc[-1]), "") if len(confirmed) else ""
    for variant in rec.variants.values():
        variant.target.checks["Daten aktuell"] = not notes
    return rec


def load_and_recommend(
    config: AppConfig,
    paths: ProjectPaths,
    asof: pd.Timestamp | None = None,
    with_overlay: bool = True,
    portfolio: Portfolio | None = None,
    simulations: int | None = None,
    base_method: str = "risk_parity",
    ready: Precomputed | None = None,
    keep: bool = False,
) -> Recommendation:
    """Lädt alles Nötige und empfiehlt; ``keep`` speichert die Eingaben für Profilwechsel."""
    end = month_end(asof)
    inputs = gather_inputs(config, paths, end, ready)
    if keep:
        inputs.save(inputs_folder(paths))
    return recommend_from(inputs, config, end, with_overlay, portfolio, simulations, base_method)
