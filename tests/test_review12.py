"""Befunde der zwölften Prüfung (E-176 bis E-182)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from navigator.allocation.base import WORLD, profile_base, unbundle_world
from navigator.allocation.chain import build_target
from navigator.allocation.holding import HoldingRisk, holding_risk
from navigator.allocation.portfolio import (
    Portfolio,
    holdings,
    quarter_key,
    read_portfolio,
    trade_plan,
    write_portfolio,
)
from navigator.allocation.profile import REAL, inflation_rate, profile_statistics
from navigator.allocation.quotas import foreign_share, hedge_plan
from navigator.config import QUADRANTS, AppConfig, load_config
from navigator.features.debt_stress import _chain
from navigator.paths import ProjectPaths
from navigator.regimes.compare import QUADRANT_SIGNS, a_drivers
from navigator.settings import apply_settings, save_at_once, with_choice

CONFIG = Path(__file__).parents[1] / "config"
ASOF = pd.Timestamp("2026-11-30")


@pytest.fixture
def own() -> AppConfig:
    """Eigene Konfiguration: Diese Tests ändern sie."""
    return load_config(CONFIG)


@pytest.fixture
def returns(own: AppConfig) -> pd.DataFrame:
    """Zufällige Renditen, Aktien deutlich unruhiger als Anleihen."""
    rng = np.random.default_rng(12)
    names = list(own.universe.enabled_assets())
    size = {"cash": 0.0003, "bond_eur_short": 0.004, "bitcoin": 0.18}
    sd = [size.get(n, 0.015 if n.startswith("bond") else 0.045) for n in names]
    days = pd.date_range(end=ASOF, periods=120, freq="ME")
    return pd.DataFrame(rng.normal(0.003, 1, (120, len(names))) * np.array(sd), days, names)


# ------------------------------------------------------------------ Bestand und Umstieg (E-178)
def test_risky_holding_is_reported(own: AppConfig, returns: pd.DataFrame) -> None:
    config = with_choice(own, "defensiv", [], "kompakt")
    target = profile_base(returns, config).weights
    held = Portfolio(pd.Series({"equity_us": 1.0}), 100_000.0)
    risk = holding_risk(held.weights, target, returns, config)
    assert risk is not None and risk.too_high
    base = profile_base(returns, config)
    assert risk.target == pytest.approx(base.volatility(), rel=1e-6), "gleiche Schätzung"
    assert risk.held_loss > risk.target_loss > 0
    plan = trade_plan(held, target, config, ASOF, risk)
    assert plan.urgent and "deutlich riskanter" in plan.message
    assert "Vorher musst du nichts tun" not in plan.message


def test_risk_of_the_target_itself_is_no_warning(own: AppConfig, returns: pd.DataFrame) -> None:
    target = profile_base(returns, own).weights
    risk = holding_risk(target, target, returns, own)
    assert risk is not None and not risk.too_high
    assert risk.held == risk.target and risk.held_loss == risk.target_loss


def test_holding_risk_uses_only_given_months(own: AppConfig, returns: pd.DataFrame) -> None:
    """Spätere Renditen ändern nichts: Aufrufer schneiden am Stichtag ab."""
    target = profile_base(returns, own).weights
    held = pd.Series({"equity_us": 1.0})
    later = returns.copy()
    later.loc[ASOF + pd.offsets.MonthEnd(1)] = -0.5
    assert holding_risk(held, target, returns, own) == holding_risk(
        held, target, later[later.index <= ASOF], own
    )


def test_arrival_matches_the_steps(own: AppConfig, returns: pd.DataFrame) -> None:
    """Das genannte Datum ist das Quartal, nach dem nichts mehr zu tun ist."""
    config = with_choice(own, "defensiv", [], "kompakt")
    target = profile_base(returns, config).weights
    held = Portfolio(pd.Series({"equity_us": 1.0}), 100_000.0)
    first = trade_plan(held, target, config, ASOF)
    assert first.capped and first.arrival is not None
    when = ASOF + pd.offsets.QuarterEnd(0)
    plan = first
    while plan.needed:
        last = when
        after = unbundle_world(plan.table["Neu"].astype(float), config)
        when = when + pd.offsets.QuarterEnd(1)
        plan = trade_plan(Portfolio(after, 100_000.0), target, config, when)
    assert first.arrival == last


def test_at_once_reaches_the_target_and_expires(
    own: AppConfig, returns: pd.DataFrame, tmp_path: Path
) -> None:
    paths = ProjectPaths(tmp_path)
    save_at_once(paths, quarter_key(ASOF))
    config = apply_settings(with_choice(own, "defensiv", [], "einfach"), paths)
    target = profile_base(returns, config).weights
    held = Portfolio(pd.Series({"equity_us": 1.0}), 100_000.0)
    plan = trade_plan(held, target, config, ASOF)
    assert plan.at_once and not plan.capped and plan.arrival is None
    assert float((plan.table["Neu"] - plan.table["Ziel"]).abs().max()) < 0.02
    later = trade_plan(held, target, config, ASOF + pd.offsets.QuarterEnd(2))
    assert not later.at_once and later.turnover <= 0.2 + 1e-9, "gilt nur im gewählten Quartal"


# ------------------------------------------------------------------ Weltfonds (E-179)
def _world(config: AppConfig, share: float, rest: dict[str, float]) -> Portfolio:
    weights = unbundle_world(pd.Series({WORLD: share} | rest), config)
    return Portfolio(weights, 100_000.0, world=share)


@pytest.mark.parametrize("split", ["risiko", "markt", "einfach"])
def test_world_fund_orders_can_be_executed(
    own: AppConfig, returns: pd.DataFrame, split: str
) -> None:
    """Nur vorhandene Fonds werden verkauft, und das Ziel wird erreicht."""
    config = with_choice(own, "wachstum", [], split)
    target = profile_base(returns, config).weights
    portfolio, when = _world(config, 1.0, {}), ASOF
    for _ in range(14):
        when = when + pd.offsets.QuarterEnd(1)
        plan = trade_plan(portfolio, target, config, when)
        table = plan.table
        assert abs(float(table["Änderung"].sum())) < 1e-9
        assert (table["Neu"] >= -1e-9).all(), "mehr verkauft als vorhanden"
        assert float(table.loc[WORLD, "Ist"]) == pytest.approx(portfolio.world)
        assert plan.turnover <= 0.2 + 1e-6
        if not plan.needed:
            break
        after = table["Neu"].astype(float).clip(lower=0.0)
        portfolio = Portfolio(
            unbundle_world(after, config), 100_000.0, world=float(after.get(WORLD, 0.0))
        )
    assert not plan.needed
    gap = portfolio.weights.sub(target, fill_value=0.0).abs().max()
    assert gap < 0.025


def test_world_fund_survives_saving(own: AppConfig, tmp_path: Path) -> None:
    path = write_portfolio(tmp_path / "portfolio.csv", {WORLD: 60_000.0, "gold": 40_000.0}, own)
    read = read_portfolio(path, own)
    assert read.world == pytest.approx(0.6)
    assert read.weights.sum() == pytest.approx(1.0)
    shown = holdings(read, own)
    assert shown[WORLD] == pytest.approx(0.6) and shown["equity_us"] == pytest.approx(0.0)


def test_excluded_region_sells_the_whole_fund(own: AppConfig, returns: pd.DataFrame) -> None:
    config = with_choice(own, "wachstum", ["equity_japan"], "markt")
    target = profile_base(returns, config).weights
    plan = trade_plan(_world(config, 0.4, {"gold": 0.6}), target, config, ASOF)
    assert float(plan.table.loc[WORLD, "Neu"]) == pytest.approx(0.0, abs=1e-9)
    assert plan.violations


def test_hedge_plan_names_the_world_fund(own: AppConfig, returns: pd.DataFrame) -> None:
    config = with_choice(own, "wachstum", [], "kompakt")
    weights = profile_base(returns, config).weights
    text = hedge_plan(weights, foreign_share(weights, config), config)
    assert "Aktien weltweit" in text and "Aktien USA" not in text


# ------------------------------------------------------------------ Gründe (E-177)
def test_reasons_support_the_regime() -> None:
    class Fake:
        def contributions(self, _w: pd.Timestamp, _r: str, axis: str) -> pd.Series:
            values = {"growth": {"g1": 0.9, "g2": -0.2}, "inflation": {"i1": -1.5, "i2": 0.4}}
            return pd.Series(values[axis])

    assert set(QUADRANT_SIGNS) == set(QUADRANTS)
    for regime, signs in QUADRANT_SIGNS.items():
        for against, wanted in ((False, 1), (True, -1)):
            table = a_drivers(Fake(), ASOF, "X", regime, 4, against)  # type: ignore[arg-type]
            direction = np.sign(table["Beitrag"]) * table["Achse"].map(signs)
            assert (direction == wanted).all()
    top = a_drivers(Fake(), ASOF, "X", "reflation")  # type: ignore[arg-type]
    assert list(top["Merkmal"]) == ["g1", "i2"], "i1 ist am größten, spricht aber dagegen"


# ------------------------------------------------------------------ Daten (E-176, E-180, E-181)
def test_corporate_bonds_match_the_example_fund(own: AppConfig) -> None:
    segments = own.universe.assets["bond_corp_ig"].segments
    assert segments[0].symbols["yfinance"] == "VFICX"
    assert all(s.maturity_years == 8.0 for s in segments[1:])


def test_credit_gap_uses_one_method() -> None:
    first = pd.Series([1.0, 2.0], pd.to_datetime(["2020-12-31", "2021-12-31"]))
    second = pd.Series([9.0, 9.0], pd.to_datetime(["2019-12-31", "2020-12-31"]))
    assert list(_chain(first, second)) == [9.0, 1.0, 2.0]
    source = (Path(__file__).parents[1] / "src/navigator/features/debt_stress.py").read_text(
        encoding="utf-8"
    )
    assert '_chain(g("credit_gap")' not in source


def test_real_return() -> None:
    index = pd.date_range("2010-01-31", periods=120, freq="ME")
    months = pd.date_range("2009-12-31", periods=121, freq="ME")
    prices = pd.Series(100 * 1.02 ** (np.arange(121) / 12), months)
    assert inflation_rate(prices, index) == pytest.approx(0.02, abs=1e-4)
    r = pd.Series(1.05 ** (1 / 12) - 1, index)
    stats = profile_statistics(r, pd.Series(0.0, index), prices)
    assert stats[REAL] == pytest.approx(1.05 / 1.02 - 1, abs=1e-4)
    assert np.isnan(profile_statistics(r, pd.Series(0.0, index), prices.iloc[60:])[REAL])
    assert np.isnan(profile_statistics(r, pd.Series(0.0, index))[REAL])


# ------------------------------------------------------------------ Quoten und Profil (E-182)
def test_quotas_that_change_the_risk_are_named(own: AppConfig, returns: pd.DataFrame) -> None:
    quotas = {"Anleihen": (0.5, 1.0), "Aktien": (0.2, 0.25)}
    regime = pd.Series(0.25, index=list(QUADRANTS))
    for chosen, expected in ((quotas, True), ({}, False)):
        config = with_choice(own, "defensiv", [], "risiko", None, chosen)
        target = build_target(profile_base(returns, config), config, regime, 0.0)
        assert any("Quoten verändern das Profil" in n for n in target.notes) is expected


def test_text_of_the_risk() -> None:
    text = HoldingRisk(0.122, 0.041, 0.45, 0.06, 1990).text
    assert "12,2 %" in text and "seit 1990" in text and "45 %" in text
    assert "Rückgang" not in HoldingRisk(0.1, 0.1).text
