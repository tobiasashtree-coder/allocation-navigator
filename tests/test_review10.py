"""Befunde der zehnten Prüfung (E-168, E-169)."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from navigator.allocation.base import profile_base
from navigator.allocation.chain import build_target, explain, lights
from navigator.allocation.overlay import apply_overlay
from navigator.allocation.portfolio import read_stamp, roll_forward, write_portfolio, write_stamp
from navigator.allocation.quotas import group_bounds, group_totals, hedge_plan, limit_tilt
from navigator.config import QUADRANTS, AppConfig, load_config
from navigator.dashboard.data import (
    choose_level,
    choose_profile,
    context_from_env,
    refresh_values,
    stale_values,
)
from navigator.paths import ProjectPaths
from navigator.settings import with_choice

APP = Path(__file__).parents[1] / "src" / "navigator" / "dashboard" / "app.py"
CONFIG = Path(__file__).parents[1] / "config"
ASOF = pd.Timestamp("2026-11-30")


@pytest.fixture
def own() -> AppConfig:
    """Eigene Konfiguration: Diese Tests ändern sie."""
    return load_config(CONFIG)


@pytest.fixture
def returns(own: AppConfig) -> pd.DataFrame:
    rng = np.random.default_rng(10)
    names = list(own.universe.enabled_assets())
    size = np.array([0.0003 if n == "cash" else 0.01 + 0.002 * i for i, n in enumerate(names)])
    days = pd.date_range(end=ASOF, periods=90, freq="ME")
    return pd.DataFrame(rng.normal(0.003, 1, (90, len(names))) * size, days, names)


# ------------------------------------------------------------- Quoten und Makro-Anpassung (E-168)
def test_binding_quota_keeps_the_other_shifts(own: AppConfig, returns: pd.DataFrame) -> None:
    """Eine Quote an der Grenze stoppt nur ihre Gruppe, nicht die ganze Anpassung."""
    probs = pd.Series([0.05, 0.1, 0.05, 0.8], index=list(QUADRANTS))  # Stagflation
    free = build_target(profile_base(returns, own), own, probs, 1.0, None, 2.0)
    bound = with_choice(own, "ausgeglichen", [], "risiko", None, {"Anleihen": (0.6, 1.0)})
    target = build_target(profile_base(returns, bound), bound, probs, 1.0, None, 2.0)
    assert all(target.checks.values()), target.checks
    moved, before = (0.5 * float(t.active.abs().sum()) for t in (target, free))
    assert moved > 0.25 * before
    assert (target.active * target.signal >= -1e-12).all(), "kein Vorzeichen dreht sich"
    texts = explain(target, lights(target, bound), probs, bound, None, 1.0)
    assert any("Quoten (Anleihen mindestens 60 %)" in x for x in texts)
    assert not any("uneins" in x or "einig" in x for x in texts)


def test_debt_overlay_respects_quotas(own: AppConfig, returns: pd.DataFrame) -> None:
    quotas = {"Aktien": (0.0, 0.12), "Anleihen": (0.6, 1.0)}
    chosen = with_choice(own, "ausgeglichen", [], "kompakt", None, quotas)
    base = profile_base(returns, chosen)
    overlay = apply_overlay(base.weights, chosen, {"US": None}, {})
    probs = pd.Series([0.1, 0.2, 0.1, 0.6], index=list(QUADRANTS))
    target = build_target(base, chosen, probs, 1.0, overlay)
    assert all(target.checks.values()), target.checks


def test_limited_tilts_respect_every_bound(own: AppConfig) -> None:
    rng = np.random.default_rng(4)
    names = [a for a in own.universe.enabled_assets() if a != "cash"]
    for _ in range(300):
        start = rng.dirichlet(np.ones(len(names)))
        totals = group_totals(pd.Series(start, names), own)
        own.base.quotas = {
            str(g): (max(0.0, float(v) - rng.random() * 0.05), min(1.0, float(v) + 0.03))
            for g, v in totals.items()
            if rng.random() < 0.7
        }
        tilt = rng.normal(0, 0.03, len(names))
        tilt = np.maximum(tilt - tilt.mean(), -start)
        tilt[tilt > 0] *= -tilt[tilt < 0].sum() / tilt[tilt > 0].sum()
        out = limit_tilt(tilt, start, names, own)
        assert abs(out.sum()) < 1e-9
        assert (out * tilt >= -1e-15).all() and (np.abs(out) <= np.abs(tilt) + 1e-12).all()
        after = group_totals(pd.Series(start + out, names), own)
        for name, (low, high) in group_bounds(own).items():
            assert low - 1e-9 <= after[name] <= high + 1e-9


def test_world_fund_moves_as_one(own: AppConfig, returns: pd.DataFrame) -> None:
    chosen = with_choice(own, "offensiv", [], "kompakt")
    probs = pd.Series([0.1, 0.7, 0.1, 0.1], index=list(QUADRANTS))
    target = build_target(profile_base(returns, chosen), chosen, probs, 1.0, None, 2.0)
    regions = target.weights[list(chosen.base.equity_mix)]
    share = regions / regions.sum()
    for name, wanted in chosen.base.equity_mix.items():
        assert share[name] == pytest.approx(wanted), name


def test_hedge_plan_covers_the_excess(own: AppConfig) -> None:
    weights = pd.Series({"equity_us": 0.05, "gold": 0.2, "bond_eur_long": 0.75})
    text = hedge_plan(weights, 0.1, own)
    assert "Aktien USA 5,0 %" in text or "Gold" in text
    assert "EUR-Staatsanleihen" not in text


# ------------------------------------------------------------------- Stand des Portfolios (E-169)
def test_stamp_follows_the_file(own: AppConfig, tmp_path: Path) -> None:
    path = write_portfolio(tmp_path / "portfolio.csv", {"gold": 1000.0}, own)
    write_stamp(path, pd.Timestamp("2026-10-05"), "USD")
    assert read_stamp(path).day == pd.Timestamp("2026-10-05")
    assert read_stamp(path).currency == "USD"
    write_portfolio(path, {"gold": 2000.0}, own)  # von Hand geändert: Änderungsdatum zählt
    assert read_stamp(path).day >= pd.Timestamp("2026-12-01") and read_stamp(path).currency == ""


def test_roll_forward_uses_only_later_months() -> None:
    days = pd.to_datetime(["2026-09-30", "2026-10-31", "2026-11-30"])
    returns = pd.DataFrame({"gold": [0.5, 0.1, 0.2], "cash": [0.0, 0.0, 0.0]}, days)
    out = roll_forward(
        pd.Series({"gold": 100.0, "cash": 50.0}), returns, pd.Timestamp("2026-09-10")
    )
    assert out["gold"] == pytest.approx(132.0) and out["cash"] == 50.0


@pytest.fixture
def project(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> ProjectPaths:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    return ProjectPaths(root, demo=True)


def test_old_values_give_no_orders(project: ProjectPaths) -> None:
    ctx = context_from_env()
    choose_profile(ctx, "ausgeglichen", [], "risiko")
    choose_level(ctx, "ohne")
    write_portfolio(project.portfolio, {"equity_us": 70_000.0, "gold": 30_000.0}, ctx.config)
    past = time.time() - 200 * 86400
    os.utime(project.portfolio, (past, past))
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception
    assert any("Deine Portfoliowerte sind vom" in x.value for x in at.warning)
    assert not any("ausgeführt" in b.label for b in at.button)
    rec = ctx.view("recommend")
    assert rec is not None
    stale = stale_values(ctx, rec)
    assert stale is not None and stale.months > 0
    refresh_values(ctx, rec, stale)
    assert stale_values(ctx, rec) is None
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert any("ausgeführt" in b.label for b in at.button)


def test_new_currency_asks_for_conversion(project: ProjectPaths) -> None:
    ctx = context_from_env()
    choose_profile(ctx, "ausgeglichen", [], "risiko")
    choose_level(ctx, "ohne")
    write_portfolio(project.portfolio, {"equity_us": 70_000.0, "gold": 30_000.0}, ctx.config)
    write_stamp(project.portfolio, pd.Timestamp("2026-12-29"), "EUR")
    choose_profile(ctx, "ausgeglichen", [], "risiko", "USD")
    rec = ctx.view("recommend")
    assert rec is not None
    stale = stale_values(ctx, rec)
    assert stale is not None and stale.rate is not None and not stale.currency_ok
    refresh_values(ctx, rec, stale)
    assert read_stamp(project.portfolio).currency == "USD"
    assert stale_values(ctx, rec) is None
