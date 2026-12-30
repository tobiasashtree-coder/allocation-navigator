"""Befunde der siebzehnten unabhängigen Prüfung (E-207 bis E-212)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from navigator.allocation.holding import keep_substitutes, todays_loss
from navigator.allocation.portfolio import RESERVE, Portfolio, trade_plan, write_portfolio
from navigator.allocation.profile import Answers, over_limit, possible_loss, suggest_profile
from navigator.config import AppConfig, IndicatorDefaults, load_config
from navigator.dashboard.data import (
    context_from_env,
    parse_flow,
    portfolio_frame,
    save_portfolio,
)
from navigator.data.pit import from_vintages, regular_periods
from navigator.data.synthetic import synthetic_linker_returns
from navigator.data.validate import check_gaps
from navigator.features.scores import pit_values, to_periods, transform
from navigator.mandates import create
from navigator.orders import orders_blocked
from navigator.paths import ProjectPaths
from navigator.reporting.track import overall, overall_markdown, own_track
from navigator.settings import settings_file, settings_problem
from navigator.track import (
    TrackError,
    compare_with_basis,
    drop_last,
    own_result,
    read_track,
    record,
)

CONFIG = Path(__file__).parents[1] / "config"
APP = Path(__file__).parents[1] / "src" / "navigator" / "dashboard" / "app.py"
ASOF = pd.Timestamp("2026-11-30")


@pytest.fixture
def own() -> AppConfig:
    return load_config(CONFIG)


# --------------------------------------------------------------- Lücken in Makroreihen (E-207)
def _steady(gap: list[str]) -> pd.Series:
    index = pd.date_range("2005-01-31", "2026-11-30", freq="ME")
    values = pd.Series(100 * 1.03 ** (np.arange(len(index)) / 12), index=index)
    return values.drop(pd.DatetimeIndex(gap))


@pytest.mark.parametrize("gap", [["2025-10-31"], ["2025-09-30", "2025-10-31"]])
def test_missing_month_does_not_shift_the_lags(gap: list[str]) -> None:
    """Konstante Inflation von 3 %: Jahres- und Dreimonatsrate sind immer gleich."""
    x = to_periods(_steady(gap), "M")
    assert len(x) == 263
    momentum = (x / x.shift(3)) ** 4 - x / x.shift(12)
    assert momentum.dropna().abs().max() < 1e-12
    assert (x / x.shift(12) - 1).dropna().sub(0.03).abs().max() < 1e-12


def test_long_gaps_stay_empty_and_nothing_is_added_at_the_end() -> None:
    long = to_periods(_steady(["2025-08-31", "2025-09-30", "2025-10-31"]), "M")
    assert long.isna().sum() == 3
    cut = _steady([]).iloc[:-1]
    assert to_periods(cut, "M").index[-1] == cut.index[-1]
    rates = pd.Series([1.0, -1.0], index=pd.DatetimeIndex(["2025-01-31", "2025-03-31"]))
    assert regular_periods(rates, "M").iloc[1] == pytest.approx(0.0)
    quarters = pd.Series([1.0, 4.0], index=pd.DatetimeIndex(["2025-03-31", "2025-09-30"]))
    assert regular_periods(quarters, "Q").iloc[1] == pytest.approx(2.0)


def test_bridge_uses_only_values_known_at_the_time(own: AppConfig) -> None:
    """Der überbrückte Monat entsteht erst, wenn der folgende Wert veröffentlicht ist."""
    raw = _steady(["2025-10-31"])
    raw = raw * (1 + 0.002 * np.sin(np.arange(len(raw))))
    frame = pd.DataFrame({"obs_date": raw.index, "value": raw.to_numpy()})
    frame["known_from"] = frame["obs_date"] + pd.Timedelta(days=12)
    lag = own.indicators.indicators["us_core_cpi"].publication_lag
    dates = pd.date_range("2024-01-31", "2026-11-30", freq="ME")
    spec = own.indicators.indicators["us_core_cpi"]

    def run(part: pd.DataFrame) -> pd.Series:
        series = from_vintages("x", part, "M", lag)
        out, _ = pit_values(series, dates, "M", lambda x: transform(x, spec, _defaults(own)))
        return out

    full = run(frame)
    for when in dates[20:26]:
        past = run(frame[frame["known_from"] <= when])
        assert past[when] == pytest.approx(full[when], nan_ok=True)
    assert full.loc["2025-12-31":].notna().all()


def _defaults(config: AppConfig) -> IndicatorDefaults:
    return config.indicators.defaults


def test_linker_and_gap_report() -> None:
    cpi = _steady(["2015-10-31"])
    real = pd.Series(1.0, index=pd.date_range("2005-01-31", "2026-11-30", freq="ME"))
    out = synthetic_linker_returns(real, cpi, 8.0)
    assert out.std() < 1e-9
    frame = pd.DataFrame({"obs_date": cpi.index.repeat(2), "value": 1.0})
    found = check_gaps(frame, "indicator.x")
    assert len(found) == 1 and "fehlenden Monaten" in found[0].message


# ------------------------------------------------------------------ Eigene Verlustgrenze (E-208)
def _statistics() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Größter Verlust": [-0.06, -0.10, -0.23, -0.38],
            "Volatilität": [0.035, 0.055, 0.075, 0.10],
            "Vorsprung vor Geldmarkt": [0.03, 0.05, 0.065, 0.075],
        },
        index=["defensiv", "ausgeglichen", "wachstum", "offensiv"],
    )


def test_suggestion_uses_the_larger_loss(own: AppConfig) -> None:
    table = _statistics()
    assert possible_loss(table, "ausgeglichen") == pytest.approx(0.125)
    assert possible_loss(table, "ausgeglichen", {"ausgeglichen": 0.16}) == pytest.approx(0.16)
    assert possible_loss(table, "ausgeglichen", {"ausgeglichen": float("nan")}) == 0.125
    assert suggest_profile(own, table, 0.15, 0.05, 8, 0.02).profile == "ausgeglichen"
    careful = suggest_profile(own, table, 0.15, 0.05, 8, 0.02, {"ausgeglichen": 0.16})
    assert careful.profile == "defensiv" and any("16 %" in r for r in careful.reasons)


def test_warning_when_the_choice_breaks_the_own_limit(own: AppConfig) -> None:
    table, answers = _statistics(), Answers(10, 6.0, 4, "2026-12-30", "defensiv")
    text = over_limit(own, table, "ausgeglichen", answers, {"ausgeglichen": 0.16})
    assert "16 %" in text and "10 %" in text and "5 Jahre" in text
    assert over_limit(own, table, "defensiv", answers) == ""
    assert over_limit(own, table, "ausgeglichen", None) == ""


def test_todays_loss_counts_from_the_first_month() -> None:
    index = pd.date_range("2015-01-31", periods=80, freq="ME")
    returns = pd.DataFrame({"a": 0.01, "b": 0.0}, index=index)
    returns.iloc[0, 0] = -0.2
    assert todays_loss(pd.Series({"a": 0.5, "b": 0.5}), returns) == pytest.approx(0.1)


# ------------------------------------------------------------- „Kompakt“ behält Verwandtes (E-209)
def test_compact_keeps_related_holdings(own: AppConfig) -> None:
    own.base.equity_split = "kompakt"
    target = pd.Series(
        {"equity_us": 0.12, "equity_europe": 0.05, "equity_japan": 0.01, "equity_em": 0.02}
        | {"infrastructure": 0.12, "bond_corp_ig": 0.25, "bond_eur_long": 0.25, "gold": 0.18}
    )
    held = pd.Series({"reits": 0.16, "bond_high_yield": 0.25, "bond_us_long": 0.10, "cash": 0.49})
    new, kept = keep_substitutes(held, target, own)
    assert float(new.sum()) == pytest.approx(1.0)
    assert new["reits"] == pytest.approx(0.12) and "infrastructure" not in new.index
    assert new["bond_high_yield"] == pytest.approx(0.125)  # riskanter: höchstens die Hälfte
    assert new["bond_us_long"] == pytest.approx(0.10) and new["bond_eur_long"] == pytest.approx(
        0.15
    )
    assert set(kept) == {"reits", "bond_high_yield", "bond_us_long"}
    again, _ = keep_substitutes(held, new, own)
    assert again.sort_index().to_dict() == pytest.approx(new.sort_index().to_dict())
    plan = trade_plan(Portfolio(held, 100_000.0), target, own, ASOF)
    assert float(plan.table["Änderung"].get("infrastructure", 0.0)) == 0.0
    assert any("Behalten möglich" in n for n in plan.notes)


def test_compact_ends_at_a_stable_portfolio(own: AppConfig) -> None:
    """Zufällige Bestände: Die Aufträge kommen an, und danach ist nichts mehr zu tun."""
    from navigator.allocation.base import WORLD, unbundle_world

    own.base.equity_split = "kompakt"
    target = pd.Series(
        {"equity_us": 0.12, "equity_europe": 0.05, "equity_japan": 0.01, "equity_em": 0.02}
        | {"infrastructure": 0.12, "bond_corp_ig": 0.25, "bond_eur_long": 0.22, "gold": 0.18}
        | {"trend": 0.03}
    )
    rng = np.random.default_rng(17)
    names = list(own.universe.enabled_assets())
    for _ in range(60):
        weights = pd.Series(rng.dirichlet(np.full(len(names), 0.3)), index=names)
        held = Portfolio(weights, 100_000.0)
        day = ASOF
        for _ in range(12):
            plan = trade_plan(held, target, own, day, forecast=False)
            if not plan.needed:
                break
            new = plan.table["Neu"].clip(lower=0.0)
            assert float(new.sum()) == pytest.approx(1.0)
            held = Portfolio(unbundle_world(new, own), 100_000.0, world=float(new.get(WORLD, 0)))
            day += pd.offsets.QuarterEnd(1)
        assert not plan.needed
        assert float(held.weights.get("bitcoin", 0.0)) <= 0.03 + 0.0051


# ------------------------------------------------------------------------------- Verlauf (E-210)
def _track(tmp_path: Path) -> Path:
    path = tmp_path / "verlauf.json"
    basis = {"a": 0.5, "b": 0.5}
    record(path, pd.Timestamp("2026-01-30"), 100_000, "EUR", 5_000, basis)
    record(path, pd.Timestamp("2026-02-27"), 112_000, "EUR", 10_000, basis)
    record(path, pd.Timestamp("2026-03-31"), 91_800, "EUR", -20_000, {"a": 1.0})
    return path


def test_return_without_payments(tmp_path: Path) -> None:
    """+2 %, dann (91.800 + 20.000) / 112.000 − 1; die erste Zahlung liegt vor dem Beginn."""
    entries = read_track(_track(tmp_path))
    assert entries[0].flow == 0.0
    result = own_result(entries, "EUR")
    assert result is not None
    assert result.total == pytest.approx(1.02 * 111_800 / 112_000 - 1)
    assert result.flows == -10_000 and result.gain == pytest.approx(1_800)
    assert np.isnan(result.annual)
    assert own_result(entries, "CHF") is None


def test_comparison_uses_the_basis_of_that_time(tmp_path: Path) -> None:
    entries = read_track(_track(tmp_path))
    result = own_result(entries, "EUR")
    assert result is not None
    index = pd.date_range("2025-12-31", periods=5, freq="ME")
    returns = pd.DataFrame({"a": [0.5, 0.5, 0.02, 0.04, 0.5], "b": [0.5, 0.5, 0, 0, 0.5]}, index)
    out = compare_with_basis(entries, result, returns)
    assert out is not None
    assert (str(out.start.date()), str(out.end.date())) == ("2026-01-31", "2026-03-31")
    # Die Umstellung auf 100 % „a“ am 31.03. darf den März nicht verändern
    assert out.basis == pytest.approx(1.01 * 1.02 - 1)
    assert out.own == pytest.approx(result.total)
    assert compare_with_basis(entries[:1], result, returns.iloc[:1]) is None


def test_same_day_replaces_the_value_and_adds_payments(tmp_path: Path) -> None:
    path = _track(tmp_path)
    record(path, pd.Timestamp("2026-03-31"), 92_800, "EUR", 1_000)
    last = read_track(path)[-1]
    assert (last.value, last.flow, len(read_track(path))) == (92_800, -19_000, 3)
    drop_last(path)
    assert len(read_track(path)) == 2


def test_currency_change_and_broken_file(tmp_path: Path) -> None:
    path = _track(tmp_path)
    record(path, pd.Timestamp("2026-04-30"), 95_000, "CHF")
    assert own_result(read_track(path), "CHF") is None
    path.write_text("[1", "utf-8")
    with pytest.raises(TrackError, match="beschädigt"):
        read_track(path)
    record(path, pd.Timestamp("2026-05-31"), 1_000, "EUR")
    assert len(read_track(path)) == 1 and path.with_suffix(".defekt.json").exists()


# --------------------------------------------------------------- Oberfläche und Berichte
@pytest.fixture
def project(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> ProjectPaths:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    return ProjectPaths(root, demo=True)


def test_saved_values_build_the_track(
    project: ProjectPaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = context_from_env()
    frame, _ = portfolio_frame(ctx)
    days = iter([pd.Timestamp("2026-11-30"), pd.Timestamp("2026-12-30")])
    now = [next(days)]
    monkeypatch.setattr("navigator.dashboard.data.today", lambda: now[0])
    frame.loc["equity_us", "Betrag"] = 60_000.0
    frame.loc["cash", "Betrag"] = 40_000.0
    frame.loc["reserve", "Betrag"] = 10_000.0
    save_portfolio(ctx, frame)
    now[0] = next(days)
    frame.loc["equity_us", "Betrag"] = 68_000.0
    save_portfolio(ctx, frame, 5_000.0)
    result, _, problem = own_track(ctx.config, ctx.paths)
    assert result is not None and not problem
    assert result.total == pytest.approx(0.03) and result.value == 108_000
    text = (ctx.paths.reports / "monthly_latest.md").read_text("utf-8")
    assert "## Dein Ergebnis" in text and "3,0 %" in text
    page = AppTest.from_file(str(APP), default_timeout=60)
    page.session_state["page"] = "Mein Verlauf"
    page.run()
    assert not page.exception


def test_all_mandates_together(project: ProjectPaths) -> None:
    ctx = context_from_env()
    write_portfolio(ctx.paths.portfolio, {"equity_us": 300_000.0, RESERVE: 1.0}, ctx.config)
    create(ctx.paths, "Stiftung Muster")
    second = context_from_env()
    write_portfolio(second.paths.portfolio, {"gold": 100_000.0}, second.config)
    table, groups, _ = overall(second.paths)
    column = "Wert EUR"
    assert float(table[column].sum()) == 400_000
    assert groups.loc["Aktien", "Anteil %"] == pytest.approx(75.0)
    assert "Summe: 400.000 EUR" in overall_markdown(second.paths)


@pytest.mark.parametrize(
    "bad",
    [{"quoten": {"Aktien": ["x", 1]}}, {"quoten": "alles"}, {"ausschluss": ["unbekannt"]}],
)
def test_unusable_rules_block_orders(project: ProjectPaths, bad: dict[str, object]) -> None:
    ctx = context_from_env()
    settings_file(ctx.paths).write_text(json.dumps({"profil": "defensiv"} | bad), "utf-8")
    problem = settings_problem(ctx.paths, ctx.config)
    assert problem and "neu festlegen" in problem
    assert "neu festgelegt" in orders_blocked(ctx.config, ctx.paths, {"x": True})


def test_negative_payments_are_read() -> None:
    assert parse_flow("-2.000") == -2_000 and parse_flow("−1.250,50") == -1_250.5
    assert parse_flow(" ") == 0 and parse_flow("500") == 500
    with pytest.raises(ValueError, match="keine Zahl"):
        parse_flow("viel")
