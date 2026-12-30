"""Backtest gesamt: Strategien, Zeiträume, Placebo, Sensitivität, Bericht (8.1 bis 8.5)."""

from __future__ import annotations

import html
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from navigator.allocation.chain import QUADRANT_LABELS
from navigator.allocation.influence import Level, levels
from navigator.allocation.overlay import asset_cap
from navigator.allocation.profile import PREMIUM_PLAIN, profile_statistics
from navigator.backtest.engine import (
    Decider,
    Inputs,
    StrategyResult,
    WeightFn,
    one_hot,
    placebo_orders,
    rebalance_dates,
    simulate,
)
from navigator.backtest.metrics import deflated_sharpe, drawdowns, metrics, metrics_display
from navigator.config import AppConfig
from navigator.data.pit import PitStore
from navigator.data.validate import markdown_table
from navigator.formatting import de, pct
from navigator.paths import ProjectPaths
from navigator.reporting.html import render_html
from navigator.runlog import utc_now, write_run

MAIN = "A mit Bestätigung durch B"
MAIN_OVERLAY = MAIN + " + Schuldenzyklus"
BASE = "Basis (statisch)"
BASE_NO_BITCOIN = "Basis ohne Bitcoin"
PLAIN_PARITY = "Risikoparität ohne Körbe"
SHRUNK_CORRELATIONS = "Basis, nur Korrelationen geschrumpft"
SPLIT_DOUBLES = "Basis, doppelte Klassen hälftig"
BASE_SPLITS = {
    "markt": "Basis, Aktienregionen nach Marktgröße",
    "einfach": "Basis, einfache Umsetzung",
    "kompakt": "Basis, kompakte Umsetzung",
}

# Zentrale Parameter der Empfehlungskette: Bezeichnung -> Pfade in base.outputs
SENSITIVITY: dict[str, list[tuple[str, str]]] = {
    "Stärke der Anpassung (Skalierung oder Grenze je Klasse)": [("tilts", "scale")],
    "Tracking-Error-Grenze": [("target_weights", "tracking_error_max")],
    "No-Trade-Band": [("target_weights", "no_trade_band_pp")],
    "Umschlaggrenze": [("target_weights", "turnover_max_quarter")],
    "Schätzfenster der Kovarianz": [("covariance", "window_months")],
    "Halbwertszeit der Kovarianz": [("covariance", "halflife_months")],
    "Steilheit der Wahrscheinlichkeiten (k)": [("rules", "logistic_k")],
}
"""Parameter mit ±50 %; nur zur Einordnung, danach wird nichts angepasst (E-167)."""


@dataclass
class BacktestResult:
    """Ergebnis des Backtests."""

    strategies: dict[str, StrategyResult]
    cash: pd.Series
    start: pd.Timestamp
    placebo: pd.DataFrame = field(default_factory=pd.DataFrame)  # Spalten IR, IR_test, Sharpe
    reference: dict[str, float] = field(default_factory=dict)
    sensitivity: pd.DataFrame = field(default_factory=pd.DataFrame)
    deflated: float = float("nan")
    n_trials: int = 0
    regimes: pd.Series = field(default_factory=pd.Series)
    influence: pd.DataFrame = field(default_factory=pd.DataFrame)  # Verlust je Rechenschritt
    level_tests: pd.DataFrame = field(default_factory=pd.DataFrame)  # Stufen mit Placebo
    dispersion: dict[str, float] = field(default_factory=dict)
    synthetic: dict[str, int] = field(default_factory=dict)  # Klasse: letztes berechnetes Jahr
    profiles: pd.DataFrame = field(default_factory=pd.DataFrame)  # Anlegerprofile (E-116)

    def p_value(self, column: str) -> float:
        """Anteil der Placebo-Folgen mit mindestens so gutem Wert wie die echte Strategie."""
        if self.placebo.empty or np.isnan(self.reference.get(column, np.nan)):
            return float("nan")
        values = self.placebo[column].dropna().to_numpy()
        return float((np.sum(values >= self.reference[column]) + 1) / (len(values) + 1))

    @property
    def placebo_p(self) -> float:
        """Haupt-p-Wert: Information Ratio gegenüber der Basis über die ganze Historie."""
        return self.p_value("IR")


def first_start(returns: pd.DataFrame, configured: str, window: int = 60) -> pd.Timestamp:
    """Frühester Termin ab ``configured`` mit mindestens ``window`` Monaten für die Kovarianz."""
    count = returns.drop(columns=["cash"], errors="ignore").notna().sum(axis=1)
    enough = count[count >= 4].index
    if len(enough) <= window:
        raise ValueError("zu wenig Historie für den Backtest")
    earliest = enough[window]
    return max(pd.Timestamp(configured) + pd.offsets.MonthEnd(0), earliest)


def _information_ratio(active: pd.Series) -> float:
    active = active.dropna()
    if len(active) < 12 or active.std() < 1e-9:
        return 0.0
    return float(active.mean() / active.std() * np.sqrt(12))


def run_backtest(
    config: AppConfig,
    inputs: Inputs,
    placebo_runs: int | None = None,
    sensitivity: bool = True,
) -> BacktestResult:
    """Alle Vergleichsstrategien (8.2) über die lange Historie."""
    bt = config.backtest
    returns = inputs.returns
    start = first_start(returns, str(bt.periods.get("long_history_start", "1973-01")))
    dates = rebalance_dates(returns.index, str(start.date()), str(bt.rebalancing["frequency"]))
    decider = Decider(config, inputs)
    costs = dict(bt.costs_bps)

    def run(
        name: str,
        fn: WeightFn,
        implementable: bool = True,
        note: str = "",
        cfg: AppConfig = config,
    ) -> StrategyResult:
        limits = cfg.base.outputs["target_weights"]
        caps = {a: c for a in returns.columns if (c := asset_cap(cfg, str(a))) is not None}
        return simulate(
            name,
            returns,
            fn,
            dates,
            costs,
            float(limits.get("no_trade_band_pp", 2.0)) / 100,
            implementable,
            note,
            caps,
            float(limits.get("turnover_max_quarter", 0.20)),
        )

    strategies: dict[str, StrategyResult] = {}

    def add(name: str, fn: WeightFn, implementable: bool = True, note: str = "") -> None:
        strategies[name] = run(name, fn, implementable, note)

    b = bt.benchmarks
    add(BASE, decider.static_base)
    add(MAIN, decider.regime("ab", False))
    if config.base.equity_split == "risiko" and config.base.equity_mix:
        for split, name in BASE_SPLITS.items():  # dieselbe Risikoparität, E-126, E-130, E-142
            custom = config.model_copy(deep=True)
            custom.base.equity_split = split  # type: ignore[assignment]
            other = Decider(custom, inputs)
            other._core = decider._core
            add(name, other.static_base)
    if "bitcoin" in returns.columns and "bitcoin" not in config.base.exclude:
        custom = config.model_copy(deep=True)
        custom.base.exclude = [*config.base.exclude, "bitcoin"]
        add(BASE_NO_BITCOIN, Decider(custom, inputs).static_base)
    if b.get("combined_with_overlay", True):
        add(MAIN_OVERLAY, decider.regime("ab", True))
    if b.get("method_a", True):
        add("nur Methode A", decider.regime("a", False))
    if b.get("method_b", True):
        add("nur Methode B", decider.regime("b", False))
    if b.get("sixty_forty"):
        add("60/40 (EUR)", decider.sixty_forty)
    if b.get("risk_parity_plain", True):
        add(PLAIN_PARITY, decider.plain_parity)
    if b.get("shrink_correlations", True):
        custom = config.model_copy(deep=True)
        custom.base.covariance["shrinkage"] = "ledoit_wolf_correlation"
        add(SHRUNK_CORRELATIONS, Decider(custom, inputs).static_base)
    if b.get("split_doubles", True):
        custom = config.model_copy(deep=True)
        custom.base.split_doubles = True
        add(SPLIT_DOUBLES, Decider(custom, inputs).static_base)
    if b.get("equal_weight", True):
        add("Gleichgewichtung", decider.equal_weight)
    if b.get("minimum_variance", True):
        add("Minimum-Varianz", decider.minimum_variance)
    if b.get("perfect_foresight", True):
        # Obergrenze: Regime von Methode A sechs Monate später, als ob heute bekannt.
        future = inputs.regimes.shift(-6)

        def foresight(t: pd.Timestamp) -> tuple[np.ndarray, float] | None:
            value = future.get(t)
            return (one_hot(str(value)), 1.0) if pd.notna(value) else None

        add(
            "Voraussicht (nicht umsetzbar)",
            decider.signal_strategy(foresight),
            implementable=False,
            note="nutzt das Regime sechs Monate später; nur als Obergrenze",
        )
    cash = returns["cash"] if "cash" in returns.columns else pd.Series(0.0, index=returns.index)
    result = BacktestResult(
        strategies,
        cash,
        dates[0],
        regimes=inputs.regimes,
        dispersion=inputs.dispersion,
        synthetic=inputs.synthetic,
    )
    base_returns = strategies[BASE].returns
    test_start = pd.Timestamp(str(bt.periods.get("test_start", "2008-01")))

    def statistics(r: pd.Series) -> dict[str, float]:
        active = r - base_returns
        return {
            "IR": _information_ratio(active),
            "IR_test": _information_ratio(active[active.index >= test_start]),
            "Sharpe": float(metrics(r, cash).get("Sharpe", np.nan)),
        }

    result.reference = statistics(strategies[MAIN].returns)
    n_placebo = int(
        placebo_runs if placebo_runs is not None else bt.placebo.get("simulations", 1000)
    )
    result.placebo = pd.DataFrame(
        [
            statistics(run("placebo", decider.signal_strategy(signal)).returns)
            for signal in _placebo_signals(decider, dates, n_placebo, int(bt.placebo["seed"]))
        ]
    )
    rows_by_profile = {}
    plain = None  # Risikoparität ohne Bitcoin, für die vorsichtige Erwartung (E-191)
    for key, profile in config.base.profiles.items():
        custom = config.model_copy(deep=True)
        custom.base.profile = key
        d = Decider(custom, inputs)
        d._core = decider._core  # die Risikoparität ist für alle Profile dieselbe
        for tilt, fn in (("", d.static_base), (MAIN, d.regime("ab", False))):
            r = run(profile.label, fn, cfg=custom).returns
            for period, part in (("gesamt", r), ("ab 2008", r[r.index >= test_start])):
                rows_by_profile[(key, tilt or BASE, period)] = profile_statistics(
                    part, cash, inputs.prices
                )
        if "bitcoin" in returns.columns and "bitcoin" not in config.base.exclude:
            without = custom.model_copy(deep=True)
            without.base.exclude = [*config.base.exclude, "bitcoin"]
            other = Decider(without, inputs)
            if plain is not None:
                other._core = plain._core
            plain = other
            careful = run(profile.label, other.static_base, cfg=without).returns
            for tilt, fn in ((BASE, other.static_base), (MAIN, other.regime("ab", False))):
                careful = run(profile.label, fn, cfg=without).returns
                later = careful[careful.index >= test_start]
                for period, part in (("gesamt", careful), ("ab 2008", later)):
                    value = profile_statistics(part, cash)["Vorsprung vor Geldmarkt"]
                    rows_by_profile[(key, tilt, period)][PREMIUM_PLAIN] = value
    if rows_by_profile:
        result.profiles = pd.DataFrame.from_dict(rows_by_profile, orient="index")
        result.profiles.index = pd.MultiIndex.from_tuples(
            list(rows_by_profile), names=["Profil", "Strategie", "Zeitraum"]
        )
    extra: list[pd.Series] = []
    if not inputs.scores.empty:
        result.influence = influence_table(decider, dates)
        level_rows: dict[str, dict[str, float | None]] = {}
        for level in _tested_levels(config):
            name = f"Einfluss: {level.label}"
            strategy = run(name, decider.level_strategy(level))
            extra.append(strategy.returns)
            real = statistics(strategy.returns)
            random = pd.DataFrame(
                [
                    statistics(run("placebo", decider.signal_strategy(s, level.scale)).returns)
                    for s in _placebo_signals(
                        decider, dates, n_placebo, int(bt.placebo["seed"]), level
                    )
                ]
            )
            m = metrics(strategy.returns, cash, base_returns, strategy.turnover, strategy.costs)
            t = strategy.returns[strategy.returns.index >= test_start]
            m_test = metrics(t, cash, base_returns)
            level_rows[level.label] = {
                "Abweichung Ø": _mean_active_share(decider, dates, level),
                "gehalten Ø": _held_active_share(strategy, strategies[BASE]),
                "Tracking Error": m.get("Tracking Error"),
                "Rendite p. a.": m.get("Rendite p. a."),
                "Sharpe": m.get("Sharpe"),
                "Max. Drawdown": m.get("Max. Drawdown"),
                "Information Ratio": real["IR"],
                "p-Wert": np.nan
                if random.empty
                else float((np.sum(random["IR"] >= real["IR"]) + 1) / (len(random) + 1)),
                "Rendite p. a. ab 2008": m_test.get("Rendite p. a."),
                "Sharpe ab 2008": m_test.get("Sharpe"),
                "Information Ratio ab 2008": real["IR_test"],
            }
            if level.key in levels(config) and level != next(iter(levels(config).values())):
                strategies[name] = strategy
        result.level_tests = pd.DataFrame.from_dict(level_rows, orient="index").rename_axis("Stufe")
    trials = [s.returns for s in strategies.values() if s.implementable]
    trials += [r for r in extra if not any(r is t for t in trials)]
    if sensitivity:
        rows = []
        span = float(bt.robustness.get("sensitivity_range", 0.5))
        for label, keys in SENSITIVITY.items():
            for factor in (1 - span, 1 + span):
                custom = config.model_copy(deep=True)
                for section, key in keys:
                    if section == "rules":
                        if inputs.scores.empty:
                            continue
                        custom.regime_map.rules.logistic_k *= factor
                        continue
                    block = (
                        custom.base.covariance
                        if section == "covariance"
                        else custom.base.outputs[section]
                    )
                    value = float(block[key]) * factor
                    block[key] = round(value) if key == "window_months" else value
                d = Decider(custom, inputs)
                own_base = base_returns
                trading = keys[0][1] in ("no_trade_band_pp", "turnover_max_quarter")
                if keys[0][0] == "covariance" or trading:  # andere Basis, Vergleich mit ihr
                    own_base = run("Sensitivität", d.static_base, cfg=custom).returns
                else:
                    d._base = decider._base
                fn = d.regime("ab", False)
                if keys[0][0] == "rules" and not inputs.scores.empty:
                    fn = d.level_strategy(next(iter(levels(custom).values())))
                r = run("Sensitivität", fn, cfg=custom).returns
                trials.append(r)
                m = metrics(r, cash, own_base)
                rows.append(
                    {
                        "Parameter": label,
                        "Faktor": factor,
                        "Rendite p. a.": m.get("Rendite p. a."),
                        "Sharpe": m.get("Sharpe"),
                        "Information Ratio": m.get("Information Ratio"),
                        "Max. Drawdown": m.get("Max. Drawdown"),
                    }
                )
        result.sensitivity = pd.DataFrame(rows)

    def excess(r: pd.Series) -> pd.Series:
        return r - cash.reindex(r.index).fillna(0.0)

    monthly = [float(e.mean() / e.std()) for r in trials if (e := excess(r)).std() > 0]
    result.n_trials = len(trials) + int(bt.robustness.get("prior_trials", 0))
    result.deflated = deflated_sharpe(
        excess(strategies[MAIN].returns),
        result.n_trials,
        float(np.var(monthly)) if monthly else 0.0,
    )
    return result


def _tested_levels(config: AppConfig) -> list[Level]:
    """Stufen der Anwendung und beide Bausteine einzeln (vor dem Lauf festgelegt, E-109)."""
    known = list(levels(config).values())
    parts = [
        Level("nur_score", "nur Score vereinheitlicht", standardize=True),
        Level("nur_richtung", "nur Vergleich der Richtung", agreement="direction"),
    ]
    return [*known[:1], *parts, *known[1:]]


def _mean_active_share(decider: Decider, dates: list[pd.Timestamp], level: Level) -> float:
    strategy = decider.level_strategy(level)
    values = [
        0.5 * float((strategy(t) - decider.static_base(t)).abs().sum())
        for t in dates
        if decider.probs("b", t) is not None and decider.level_signal(level, t) is not None
    ]
    return float(np.mean(values)) if values else float("nan")


def _held_active_share(strategy: StrategyResult, base: StrategyResult) -> float:
    """Tatsächlich gehaltene Abweichung: nach No-Trade-Band, Umschlaggrenze und Kursdrift."""
    gap = (strategy.weights - base.weights).dropna(how="all").abs().sum(axis=1)
    return 0.5 * float(gap.mean())


def influence_table(decider: Decider, dates: list[pd.Timestamp]) -> pd.DataFrame:
    """Durchschnittlich umgeschichteter Anteil je Rechenschritt: Wo bleibt der Makro-Einfluss?"""
    level = Level("", "", standardize=True)
    names = [
        "Ein Umfeld sicher, beide Methoden einig",
        "mit vereinheitlichtem Score",
        "mit den tatsächlichen Wahrscheinlichkeiten",
        "mit der Übereinstimmung von A und B",
    ]
    rows: dict[str, list[float]] = {n: [] for n in names}
    for t in dates:
        a, b, sure = decider.probs("a", t), decider.probs("b", t), decider.level_signal(level, t)
        if a is None or b is None or sure is None:
            continue
        base = decider.static_base(t)
        certain = np.eye(len(a))[int(np.argmax(a))]
        for name, probs, strength in (
            (names[0], certain, 1.0),
            (names[1], sure[0], 1.0),
            (names[2], a, 1.0),
            (names[3], a, decider.conviction(t)),
        ):
            moved = 0.5 * float((decider.tilted(t, probs, strength) - base).abs().sum())
            rows[name].append(moved)
    frame = pd.DataFrame(rows)
    if frame.empty:
        return pd.DataFrame()
    return pd.DataFrame(
        {"Durchschnitt %": frame.mean() * 100, "zuletzt %": frame.iloc[-1] * 100}
    ).rename_axis("Umgeschichteter Anteil des Portfolios")


def _placebo_signals(
    decider: Decider, dates: list[pd.Timestamp], n: int, seed: int, level: Level | None = None
) -> Iterator[Callable[[pd.Timestamp], tuple[np.ndarray, float] | None]]:
    """Signale der Hauptstrategie (Wahrscheinlichkeiten, Überzeugung) in zufälliger Reihenfolge."""
    index = decider.inputs.returns.index
    months = [
        t
        for t in index[index >= dates[0]]
        if decider.probs("a", t) is not None and pd.notna(decider.inputs.conviction.get(t))
    ]
    signals = [
        (decider.probs("a", t), decider.conviction(t))
        if level is None
        else decider.level_signal(level, t)
        for t in months
    ]
    regimes = decider.inputs.regimes.reindex(pd.DatetimeIndex(months))
    for order in placebo_orders(regimes, n, seed):
        shuffled = {t: signals[k] for t, k in zip(months, order, strict=True)}
        yield shuffled.get


# --------------------------------------------------------------------- Bericht
def profiles_display(profiles: pd.DataFrame, period: str, strategy: str = BASE) -> pd.DataFrame:
    """Kennzahlen je Anlegerprofil als lesbare Tabelle."""
    if profiles.empty:
        return pd.DataFrame()
    part = profiles.xs((strategy, period), level=("Strategie", "Zeitraum"))
    out = pd.DataFrame(index=part.index)
    for column in part.columns:
        if column.startswith("Längste"):
            out[column] = [de(v, 0) for v in part[column]]
        elif not part[column].isna().all():
            out[column] = [pct(v) for v in part[column]]
    return out


STRESS_NAMES = {
    "stagflation_1970s": "Stagflation der 1970er",
    "dotcom": "Platzen der Dotcom-Blase",
    "financial_crisis": "Finanzkrise",
    "covid": "Corona-Einbruch",
    "inflation_2022": "Inflation und Zinsanstieg 2022",
}


def _synthetic_text(config: AppConfig, result: BacktestResult) -> str:
    """Welche Klassen bis wann auf berechneten Renditen beruhen, aus den Daten des Laufs."""
    names = {k: a.name.split(" (")[0] for k, a in config.universe.assets.items()}
    parts = [f"{names.get(k, k)} bis {year}" for k, year in result.synthetic.items()]
    return ", ".join(parts) or "keine im Zeitraum"


def _profile_lines(config: AppConfig, result: BacktestResult) -> list[str]:
    if result.profiles.empty:
        return []
    names = {k: f"{p.label} ({p.text})" for k, p in config.base.profiles.items()}
    lines = [
        "## Anlegerprofile",
        "",
        "Feste Mischungen aus Basis, Aktien weltweit und Geldmarkt (E-116), nach Kosten, je "
        "Zeitraum ohne und mit Makro-Anpassung (Stufe Zurückhaltend). Alle Renditen sind nominal; "
        "„nach Inflation“ zieht die Verbraucherpreise der Basiswährung ab, soweit es sie gibt. "
        "Unterschiede von einigen Zehntelpunkten zwischen den Tabellen können allein daran liegen, "
        "wann das 2-Punkte-Band eine Umschichtung auslöst; sie sind kein Beleg für einen Vorteil.",
        "",
    ]
    for period in ("gesamt", "ab 2008"):
        for strategy, label in ((BASE, "ohne Anpassung"), (MAIN, "mit Anpassung")):
            table = profiles_display(result.profiles, period, strategy).rename(index=names)
            lines += [f"**{period}, {label}**", "", markdown_table(table, "{}")]
    return lines


def _influence_lines(result: BacktestResult) -> list[str]:
    if result.influence.empty:
        return []
    lines = [
        "## Makro-Einfluss: Wo er verloren geht",
        "",
        markdown_table(result.influence, "{:.1f}"),
    ]
    if result.dispersion:
        lines += [
            "Üblicher Ausschlag (Standardabweichung): "
            + ", ".join(f"{k} {de(v, 2)}" for k, v in result.dispersion.items())
            + ". Die Umrechnung in Wahrscheinlichkeiten ist auf 1 ausgelegt.",
            "",
        ]
    lines += [
        "## Makro-Einfluss: Stufen im Vergleich",
        "",
        "Stufen und Bausteine standen vor dem Lauf fest (E-109). Jede Stufe hat ihren eigenen "
        "Placebo-Test. „Abweichung Ø“ vergleicht die Ziele mit der Basis, „gehalten Ø“ die "
        "Bestände: Unter 2 Prozentpunkten wird nicht gehandelt.",
        "",
        markdown_table(metrics_display(result.level_tests)),
    ]
    return lines


def _period_table(result: BacktestResult, start: str | None, end: str | None) -> pd.DataFrame:
    base = result.strategies[BASE].returns
    rows = {}
    for name, s in result.strategies.items():
        r = s.returns
        if start:
            r = r[r.index >= pd.Timestamp(start)]
        if end:
            r = r[r.index <= pd.Timestamp(end) + pd.offsets.MonthEnd(0)]
        m = metrics(r, result.cash, base, s.turnover, s.costs)
        if m:
            rows[name + ("" if s.implementable else " *")] = m
    return pd.DataFrame.from_dict(rows, orient="index").rename_axis("Strategie")


def _svg_lines(series: dict[str, pd.Series], title: str, log: bool = True) -> str:
    width, height, pad = 900, 320, 40
    frames = {k: v.dropna() for k, v in series.items() if not v.dropna().empty}
    if not frames:
        return ""
    all_vals = pd.concat(frames.values())
    lo, hi = float(all_vals.min()), float(all_vals.max())
    if log:
        lo, hi = np.log(max(lo, 1e-6)), np.log(hi)
    start = min(v.index.min() for v in frames.values())
    end = max(v.index.max() for v in frames.values())
    span = (end - start).days or 1
    colors = [
        "#1f77b4",
        "#d62728",
        "#2ca02c",
        "#9467bd",
        "#ff7f0e",
        "#8c564b",
        "#7f7f7f",
        "#17becf",
        "#bcbd22",
        "#e377c2",
    ]
    parts = [
        f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" '
        'style="max-width:100%">',
        f'<text x="{pad}" y="20" font-size="14">{html.escape(title)}</text>',
    ]
    for i, (name, s) in enumerate(frames.items()):
        pts = []
        for d, v in s.items():
            x = pad + (d - start).days / span * (width - 2 * pad)
            val = np.log(max(v, 1e-6)) if log else v
            y = height - pad - (val - lo) / ((hi - lo) or 1) * (height - 2 * pad)
            pts.append(f"{x:.1f},{y:.1f}")
        color = colors[i % len(colors)]
        parts.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="1.4" points="{" ".join(pts)}"/>'
        )
        parts.append(
            f'<text x="{width - 230}" y="{40 + 14 * i}" font-size="11" fill="{color}">'
            f"{html.escape(name)}</text>"
        )
    parts.append(f'<text x="{pad}" y="{height - 10}" font-size="11">{start.year}</text>')
    parts.append(f'<text x="{width - pad - 30}" y="{height - 10}" font-size="11">{end.year}</text>')
    parts.append("</svg>")
    return "".join(parts)


def write_report(
    config: AppConfig, paths: ProjectPaths, result: BacktestResult
) -> tuple[Path, Path]:
    """Markdown- und HTML-Bericht (8.5)."""
    paths.reports.mkdir(parents=True, exist_ok=True)
    p = config.backtest.periods
    lines = ["# Backtest", ""]
    if paths.demo:
        lines += [
            "> **DEMO-DATEN.** Synthetische Reihen; keine Aussage über Märkte oder Strategien.",
            "",
        ]
    lines += [
        f"Erstellt: {utc_now():%d.%m.%Y %H:%M} UTC · "
        f"Basiswährung {config.currency.base} · "
        f"Konfigurations-Hash `{config.config_hash[:12]}` (Parameter vor dem Lauf festgeschrieben)",
        "",
        f"Start {result.start:%d.%m.%Y} (erste Entscheidung mit 60 Monaten Historie), "
        "quartalsweise Umschichtung mit No-Trade-Band, Kosten je Klasse. "
        "* = nicht umsetzbar (Obergrenze). „Mehrrendite risikogleich“ ist der Vorsprung bei "
        "gleicher Volatilität wie die Basis.",
        "",
        "Einschränkungen: Die Eurozone-Reihen und der OECD-Frühindikator gibt es nur im heutigen, "
        "nachträglich revidierten Stand; sie gelten erst nach ihrer Veröffentlichungsfrist als "
        "bekannt. Auch US-Reihen gibt es in damaliger Fassung erst, seit Datenstände gespeichert "
        "werden (ALFRED); davor zählt der erste gespeicherte Stand mit derselben Frist. Den Anteil "
        "je Reihe nennt der Validierungsbericht. "
        "Trendfolge beruht bis 2019 auf einer Faktorreihe (AQR) mit angenommenen Kosten, "
        "Bitcoin gibt es ab 2010; "
        "dass es heute dazugehört, ist Wissen im Nachhinein (Vergleich: Basis ohne "
        "Bitcoin). Wo Aktien nach Marktgröße verteilt sind (60/40, Weltmarkt, Einfach, Kompakt, "
        "Wachstum, Offensiv), gelten die damaligen Marktgewichte, geschätzt aus sieben "
        "gerundeten Stützjahren und den Renditen dazwischen; vor 1997 ist das grob (E-159). "
        "Gold beruht bis 2004 auf Monatsdurchschnitten; das glättet die "
        "Schwankung und kann sein Gewicht erhöhen. "
        "Rückgänge sind aus Monatsendwerten gerechnet, innerhalb eines Monats waren sie höher. Wo "
        "Ersatzreihen an echte Fonds anschließen, nutzt die Angleichung die ersten 36 Monate nach "
        f"der Naht. Berechnete Anleiherenditen ({_synthetic_text(config, result)}) laufen den "
        "späteren Fonds nur grob gleich: Die Korrelation "
        "liegt bei 0,6 bis 0,9 statt der angestrebten 0,95 (Prüfbericht der Daten, „Synthetische "
        "Reihen gegen Fonds“). Die Zeit davor ist deshalb eine Näherung. Der Prüfzeitraum ist "
        "nicht unberührt (Regeln wurden im November 2026 "
        "nach Ansicht von Episoden ab 2008 gewählt, die Kette im Dezember 2026 nach dem ersten "
        "Backtest umgebaut). Die Schwellen des Schuldenzyklus beruhen auf Daten bis 2020. Das "
        "Overlay läuft hier mit der gemessenen, in der Empfehlung mit der manuellen Phase.",
        "",
        f"## Prüfzeitraum ab {p.get('test_start', '2008-01')} "
        "(überwiegend echte Fonds, einzelne Ersatzreihen)",
        "",
        markdown_table(
            metrics_display(_period_table(result, str(p.get("test_start", "2008-01")), None))
        ),
        f"## Entwicklungszeitraum bis {p.get('development_end', '2007-12')} "
        "(mit Backfill, teils synthetisch)",
        "",
        markdown_table(
            metrics_display(_period_table(result, None, str(p.get("development_end", "2007-12"))))
        ),
        "## Gesamte Historie",
        "",
        markdown_table(metrics_display(_period_table(result, None, None))),
        "## Stressphasen (Rendite über die Phase in %)",
        "",
    ]
    stress_rows = {}
    labels = {
        "IR": "Information Ratio, gesamte Historie (Hauptmaß)",
        "IR_test": "Information Ratio, Prüfzeitraum",
        "Sharpe": "Sharpe Ratio, gesamte Historie",
    }
    placebo = pd.DataFrame(
        {
            "Maß": list(labels.values()),
            "echte Strategie": [result.reference.get(k, np.nan) for k in labels],
            "Placebo Median": [
                float(result.placebo[k].median()) if not result.placebo.empty else np.nan
                for k in labels
            ],
            "p-Wert": [result.p_value(k) for k in labels],
        }
    ).set_index("Maß")
    for label, (a, b) in dict(p.get("stress", {})).items():
        row = {}
        for name, s in result.strategies.items():
            r = s.returns[
                (s.returns.index >= pd.Timestamp(a))
                & (s.returns.index <= pd.Timestamp(b) + pd.offsets.MonthEnd(0))
            ]
            row[name] = float((1 + r).prod() - 1) * 100 if len(r) else np.nan
        first = max(pd.Timestamp(a), result.start + pd.offsets.MonthBegin(1))
        stress_rows[f"{STRESS_NAMES.get(label, label)} ({first:%Y-%m} bis {b})"] = row
    lines += [
        markdown_table(
            pd.DataFrame.from_dict(stress_rows, orient="index").rename_axis("Phase"), "{:+.1f}"
        )
    ]
    lines += [
        "## Placebo: gleiche Abweichungen, zufälliger Zeitpunkt",
        "",
        f"{len(result.placebo)} zufällige Reihenfolgen der Regime-Episoden von „{MAIN}“. Ein "
        "p-Wert unter 0,05 hieße: Das Timing ist besser als Zufall.",
        "",
        markdown_table(placebo, "{:.3f}"),
        *_profile_lines(config, result),
        *_influence_lines(result),
        f"## Sensitivität (Parameter ±50 %, „{MAIN}“)",
        "",
        "Die Information Ratio vergleicht mit der Basis; ändert der Parameter auch die Basis, dann "
        "mit dieser. Nicht geprüft ist das Fenster der z-Werte. Unterschiede von wenigen "
        "Hundertsteln oder Zehnteln sind Zufall: Bei gut 50 Jahren schwankt eine Information Ratio "
        "schon ohne jeden Effekt um etwa ±0,14. Kein Wert belegt einen Vorteil.",
        "",
        markdown_table(metrics_display(result.sensitivity)),
        f"## Deflated Sharpe Ratio: {de(result.deflated, 3)} bei {result.n_trials} getesteten "
        "Varianten",
        "",
        "Einschließlich der Varianten des ersten Backtests. Die Varianten sind einander ähnlich, "
        "der Wert fällt deshalb eher zu hoch aus. Er prüft nur, ob die Strategie überhaupt eine "
        "Überrendite gegenüber Cash hatte, nicht ob sie besser als die Basis war; dafür steht der "
        "Placebo-Test.",
        "",
        "## Rendite je Regime (Methode A, Monatsmittel in %)",
        "",
    ]
    regime_rows = {}
    for name, s in result.strategies.items():
        aligned = result.regimes.shift(1).reindex(s.returns.index)
        regime_rows[name] = (s.returns.groupby(aligned).mean() * 100).to_dict()
    lines += [
        markdown_table(
            pd.DataFrame.from_dict(regime_rows, orient="index")
            .rename(columns=QUADRANT_LABELS)
            .rename_axis("Strategie"),
            "{:+.2f}",
        )
    ]
    md = paths.reports / "backtest_latest.md"
    md.write_text("\n".join(lines), encoding="utf-8")
    wealth = {k: (1 + s.returns).cumprod() for k, s in result.strategies.items()}
    shown = (BASE, MAIN, "60/40 (EUR)")
    dd = {k: drawdowns(s.returns) for k, s in result.strategies.items() if k in shown}
    charts = _svg_lines(wealth, "Wertentwicklung (log)") + _svg_lines(
        {k: v + 1 for k, v in dd.items()}, "Drawdown", log=False
    )
    page = render_html("\n".join(lines), "Backtest", charts)
    page_path = paths.reports / "backtest_latest.html"
    page_path.write_text(page, encoding="utf-8")
    write_run(
        paths.runs,
        "backtest",
        config.config_hash,
        {"demo": paths.demo, "start": str(result.start.date()), "placebo_p": result.placebo_p},
    )
    return md, page_path


def load_inputs(config: AppConfig, paths: ProjectPaths, end: pd.Timestamp) -> Inputs:
    """Lädt Universum, Regime beider Methoden und Schuldenzyklus (je Monatsende, Point-in-Time)."""
    from navigator.config import QUADRANTS
    from navigator.data.pipeline import make_cache, make_providers
    from navigator.data.universe import SeriesLoader, UniverseBuilder
    from navigator.features.debt_stress import run_debt_stress
    from navigator.regimes import method_b
    from navigator.regimes.method_a import load_and_run

    store = PitStore(paths.pit)
    loader = SeriesLoader(make_cache(config, paths), make_providers(config, paths))
    universe = UniverseBuilder(config, loader).build(config.currency.base, end)
    result_a = load_and_run(config, paths, "1960-01", end)
    cmp = method_b.run_comparison(config, store, result_a.dates, result_a)
    debt = run_debt_stress(config, store, end)
    us = debt.monthly.get("US", pd.DataFrame())
    scores = pd.DataFrame({c: f["score"] for c, f in debt.monthly.items() if "score" in f})
    a = result_a.scores
    dispersion = {
        "einzelner Indikator": float(a.z.std().mean()),
        "Score einer Region (USA)": float(a.region_scores["US"].std().mean()),
        "Score insgesamt": float(a.global_scores.std().mean()),
    }
    table = result_a.regimes[method_b.COMPARE_REGION]
    return Inputs(
        returns=universe.returns[universe.returns.index <= end],
        probs={
            "a": result_a.regimes[method_b.COMPARE_REGION][[f"p_{q}" for q in QUADRANTS]],
            "b": cmp.b.probs.rename(columns={q: f"p_{q}" for q in QUADRANTS}),
        },
        conviction=cmp.conviction,
        regimes=result_a.regimes[method_b.COMPARE_REGION]["regime"],
        debt_phase=us["phase"] if "phase" in us else pd.Series(dtype=object),
        debt_scores=scores,
        scores=table[["growth", "inflation"]],
        dispersion=dispersion,
        synthetic=synthetic_years(universe.segment),
        prices=consumer_prices(config, store),
    )


def synthetic_years(segment: pd.DataFrame) -> dict[str, int]:
    """Letztes Jahr je Klasse, dessen Rendite aus Zinsen berechnet ist."""
    out = {}
    for asset in segment.columns:
        used = segment[asset].dropna().astype(str)
        computed = used[used.str.startswith("synth")]
        if len(computed):
            out[str(asset)] = int(computed.index[-1].year)
    return out


PRICE_INDEX = {"EUR": "ea_hicp", "USD": "us_cpi_nsa"}


def consumer_prices(config: AppConfig, store: PitStore) -> pd.Series:
    """Verbraucherpreise der Basiswährung, heutiger Stand; leer, wenn sie fehlen (E-181).

    Sie dienen nur der Rendite nach Inflation im Rückblick und gehen in keine Entscheidung ein.
    """
    key = PRICE_INDEX.get(config.currency.base)
    series = None if key is None else store.load(f"indicator.{key}")
    return pd.Series(dtype="float64") if series is None else series.latest()
