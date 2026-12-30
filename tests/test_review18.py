"""Befunde der achtzehnten unabhängigen Prüfung (E-213 bis E-217)."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from navigator.allocation.flows import flow_orders
from navigator.allocation.holding import HoldingRisk, holding_risk
from navigator.allocation.portfolio import Portfolio, trade_plan
from navigator.allocation.recommend import inputs_folder
from navigator.config import AppConfig, load_config
from navigator.dashboard.data import context_from_env, target_loss, todays_losses
from navigator.orders import orders_blocked
from navigator.paths import ProjectPaths

CONFIG = Path(__file__).parents[1] / "config"
APP = Path(__file__).parents[1] / "src" / "navigator" / "dashboard" / "app.py"
ASOF = pd.Timestamp("2026-10-31")
TARGET = pd.Series(
    {"equity_us": 0.15, "equity_europe": 0.10, "bond_eur_long": 0.20, "bond_eur_short": 0.15}
    | {"bond_corp_ig": 0.10, "gold": 0.10, "commodities": 0.08, "reits": 0.07, "trend": 0.05}
)


@pytest.fixture
def own() -> AppConfig:
    return load_config(CONFIG)


# ------------------------------------------------------------------ Zahlungen (E-213)
@pytest.mark.parametrize("amount", [200.0, -300.0, 1_000.0, -5_000.0])
def test_small_payments_make_few_orders(own: AppConfig, amount: float) -> None:
    """Kein Auftrag unter 0,5 % des Vermögens, außer es ist der einzige."""
    rng = np.random.default_rng(18)
    for _ in range(60):
        weights = TARGET * rng.uniform(0.85, 1.15, len(TARGET))
        held = Portfolio(weights / weights.sum(), 40_000.0)
        table = flow_orders(held, TARGET, amount, own)
        orders = table[table["Betrag"].abs() > 0.005]
        assert float(table["Betrag"].sum()) == pytest.approx(amount, abs=0.01)
        assert len(orders) <= max(1, int(abs(amount) / (0.005 * (40_000 + amount))))
        after = 40_000 + amount
        before = (table["Ziel"] * after - table["Ist"] * 40_000).abs()
        gap = (table["Ziel"] - table["Neu"]).abs() * after
        assert (gap <= np.maximum(before, 0.005 * after) + 0.01).all(), (
            "höchstens ein Mindestauftrag"
        )


def test_quota_and_exclusion_come_before_the_minimum(own: AppConfig) -> None:
    own.base.exclude = ["gold"]
    target = TARGET.drop("gold") / TARGET.drop("gold").sum()
    weights = target * 0.999
    weights["gold"] = 0.001
    table = flow_orders(Portfolio(weights, 100_000.0), target, -5_000.0, own)
    assert float(table.loc["gold", "Betrag"]) == pytest.approx(-100.0)


# ---------------------------------------------------------- Bestand gegen eigene Grenze (E-214)
def test_risk_warning_knows_the_own_limit(own: AppConfig) -> None:
    calm = HoldingRisk(0.070, 0.069, 0.17, 0.15, 1971)
    assert not calm.too_high
    limited = HoldingRisk(0.070, 0.069, 0.17, 0.15, 1971, 0.15)
    assert limited.too_high and not limited.above_target
    assert "aushalten" in limited.headline and "höchstens 15 %" in limited.text
    assert HoldingRisk(0.070, 0.069, 0.21, 0.15, 1971).above_target, "Rückgang zählt auch allein"
    assert not HoldingRisk(0.07, 0.07, 0.20, 0.20, 1971, 0.15).too_high, "Ziel ist gleich riskant"


def test_near_the_target_nothing_is_urgent(own: AppConfig) -> None:
    index = pd.date_range("2010-01-31", periods=200, freq="ME")
    rng = np.random.default_rng(1)
    returns = pd.DataFrame(rng.normal(0.004, 0.03, (200, len(TARGET))), index, TARGET.index)
    held = TARGET.copy()
    held["equity_us"] += 0.015
    held["bond_eur_short"] -= 0.015
    risk = holding_risk(held, TARGET, returns, own, 0.01)
    plan = trade_plan(Portfolio(held, 100_000.0), TARGET, own, ASOF, risk)
    assert not plan.needed and not plan.risky and "Kein Handlungsbedarf" in plan.message


def test_no_sale_no_word_about_sales(own: AppConfig) -> None:
    held = TARGET * 0.7
    held["cash"] = 0.3
    message = trade_plan(Portfolio(held, 100_000.0), TARGET, own, ASOF).message
    assert "Freies Geld" in message and "Verkäufe" not in message


# ------------------------------------------------------------------------------ Oberfläche
@pytest.fixture
def project(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> ProjectPaths:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    return ProjectPaths(root, demo=True)


def test_broken_returns_block_orders(project: ProjectPaths) -> None:
    ctx = context_from_env()
    (inputs_folder(ctx.paths) / "returns.parquet").write_bytes(b"kaputt")
    text = orders_blocked(ctx.config, ctx.paths, {"x": True}, need_choice=False)
    assert "Risikoprüfung" in text


def test_broken_result_is_named(project: ProjectPaths) -> None:
    ctx = context_from_env()
    (ctx.paths.reports / "snapshot" / "recommend.json").write_text("{", "utf-8")
    page = AppTest.from_file(str(APP), default_timeout=60).run()
    assert not page.exception
    assert any("nicht lesbar" in str(h.proto.body) for h in page.get("html"))


def test_profile_and_overview_use_the_same_loss(project: ProjectPaths) -> None:
    from navigator.allocation.portfolio import write_portfolio

    ctx = context_from_env()
    ctx.config.base.equity_split = "kompakt"
    write_portfolio(
        ctx.paths.portfolio, {"bond_high_yield": 50_000.0, "cash": 50_000.0}, ctx.config
    )
    rec = ctx.view("recommend")
    assert rec is not None
    own = target_loss(ctx, rec, str(ctx.config.base.outputs["main_variant"]))
    assert todays_losses(ctx)[ctx.config.base.profile] >= own > 0
