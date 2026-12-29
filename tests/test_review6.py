"""Regressionstests zu den Befunden der sechsten Prüfung (E-147 bis E-151)."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from navigator.allocation.base import BaseAllocation, merge_compact, profile_base
from navigator.allocation.portfolio import Portfolio, record_trades, trade_plan
from navigator.allocation.recommend import (
    Diagnosis,
    RecommendInputs,
    assumption_check,
    assumption_text,
    inputs_folder,
)
from navigator.config import QUADRANTS, AppConfig, load_config
from navigator.dashboard.data import choose_profile, context_from_env, implementation_facts
from navigator.paths import ProjectPaths
from navigator.reporting.views import View, headline, snapshot_path
from navigator.settings import save_level, with_choice

ROOT = Path(__file__).parents[1]
APP = ROOT / "src" / "navigator" / "dashboard" / "app.py"
SAFE = ["bond_eur_short", "bond_eur_long", "bond_us_long", "bond_inflation_linked"]
RISKY = ["bond_corp_ig", "bond_high_yield", "bond_em"]


@pytest.fixture
def project(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> ProjectPaths:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    return ProjectPaths(root, demo=True)


# ------------------------------------------------------- Kompakt (E-147)
def test_compact_keeps_safe_and_risky_bonds_apart(project: ProjectPaths) -> None:
    ctx = context_from_env()
    inputs = RecommendInputs.load(inputs_folder(project))
    assert inputs is not None
    for profile in ctx.config.base.profiles:
        full = profile_base(inputs.returns, with_choice(ctx.config, profile, [], "markt")).weights
        small = profile_base(
            inputs.returns, with_choice(ctx.config, profile, [], "kompakt")
        ).weights
        for group in (SAFE, RISKY, ["gold", "commodities"], ["infrastructure", "reits"]):
            assert small.reindex(group).sum() == pytest.approx(full.reindex(group).sum())
        assert small.sum() == pytest.approx(1.0)


def test_compact_moves_as_smoothly_as_the_full_version(config: AppConfig) -> None:
    """Kleine Änderungen der Gewichte ergeben kleine Änderungen im Ergebnis, ohne Sprünge."""
    compact = with_choice(config, "offensiv", [], "kompakt")
    assets = [a for a in config.universe.enabled_assets() if a != "cash"]
    rng = np.random.default_rng(4)
    cov = pd.DataFrame(np.eye(len(assets)), assets, assets)

    def merged(weights: pd.Series) -> pd.Series:
        base = BaseAllocation(weights, cov, 0.0, pd.Series(dtype=float), {})
        return merge_compact(base, compact).weights

    for _ in range(100):
        a = pd.Series(rng.dirichlet(np.ones(len(assets))), assets)
        b = a * rng.uniform(0.9, 1.1, len(assets))
        b = b / b.sum()
        change = merged(a).sub(merged(b), fill_value=0.0).abs().sum()
        assert change <= (a - b).abs().sum() + 1e-12


def test_compact_replaces_an_excluded_representative(config: AppConfig) -> None:
    custom = with_choice(config, "ausgeglichen", ["gold"], "kompakt")
    weights = pd.Series({"commodities": 0.5, "trend": 0.3, "bitcoin": 0.2})
    cov = pd.DataFrame(np.eye(3), weights.index, weights.index)
    out = merge_compact(BaseAllocation(weights, cov, 0.0, pd.Series(dtype=float), {}), custom)
    assert dict(out.weights) == {"commodities": 0.5, "trend": 0.5}


def test_facts_name_volatility_and_largest_position(project: ProjectPaths) -> None:
    facts = implementation_facts(context_from_env())
    assert set(facts) == {"risiko", "markt", "einfach", "kompakt"}
    for item in facts.values():
        assert 0.01 < item.volatility < 0.3 and 0 < item.weight < 1 and item.largest


def test_headline_never_names_a_class_inside_the_world_fund(project: ProjectPaths) -> None:
    ctx = context_from_env()
    choose_profile(ctx, "ausgeglichen", [], "kompakt")
    rec = ctx.view("recommend")
    assert rec is not None
    for variant in ("ab", "ab@ausgewogen", "ab@stark"):
        text = headline(rec, variant, ctx.config)
        assert not any(r in text for r in ("USA", "Europa", "Japan", "Aktien Schwellen")), text


# ------------------------------------------------------- Kleinstaufträge (E-148)
def test_no_tiny_orders_after_execution(config: AppConfig, tmp_path: Path) -> None:
    """Plan ausführen, danach gibt es keine Aufträge unter der Mindestgröße."""
    rng = np.random.default_rng(11)
    assets = [a for a in config.universe.enabled_assets() if a != "cash"]
    minimum = float(config.base.outputs["target_weights"]["min_trade_pp"]) / 100
    stamp = pd.Timestamp("2026-11-30")
    for case in range(60):
        target = pd.Series(rng.dirichlet(np.ones(len(assets))), assets)
        target["bitcoin"] = min(target["bitcoin"], 0.02)
        target = target / target.sum()
        start = pd.Series(rng.dirichlet(np.ones(3)), list(rng.choice(assets[:12], 3, False)))
        path = tmp_path / f"{case}.json"
        first = trade_plan(Portfolio(start, 1e5), target, config, stamp)
        record_trades(path, stamp, first.turnover)
        trades = [{"quartal": "2026-12-31", "verkauft": first.turnover}]
        held = first.table["Neu"].astype(float)
        second = trade_plan(Portfolio(held, 1e5, trades=trades), target, config, stamp)
        if second.needed:
            moved = second.table["Änderung"].abs()
            assert moved[moved > 5e-5].min() >= minimum - 1e-9 or moved.sum() / 2 >= 0.02


def test_forced_sales_are_never_shortened(config: AppConfig) -> None:
    custom = with_choice(config, "ausgeglichen", ["gold"], "risiko")
    assets = [a for a in config.universe.enabled_assets() if a not in ("cash", "gold", "bitcoin")]
    rng = np.random.default_rng(2)
    for _ in range(50):
        target = pd.Series(rng.dirichlet(np.ones(len(assets))), assets)
        held = target * 0.97
        held["gold"] = 0.03
        plan = trade_plan(Portfolio(held, 1e5), target, custom, pd.Timestamp("2026-11-30"))
        assert plan.table.loc["gold", "Neu"] == pytest.approx(0.0, abs=1e-9)


# ------------------------------------------------------- Annahmen (E-149)
def test_assumption_check_counts_signs() -> None:
    index = ["x", "y"]
    assumed = pd.DataFrame({q: [0.05, -0.05] for q in QUADRANTS}, index=index)
    seen = pd.DataFrame({q: [0.02, 0.03] for q in QUADRANTS}, index=index)
    counts = pd.DataFrame({q: [100, 100] for q in QUADRANTS}, index=index)
    counts.loc["y", QUADRANTS[0]] = 3  # zu wenig Historie zählt nicht
    check = assumption_check(Diagnosis(assumed, seen, counts, None))
    assert check[QUADRANTS[0]] == [1, 1] and check[QUADRANTS[1]] == [1, 2]
    assert "4 von 7" in assumption_text(check)
    assert assumption_text({q: [0, 0] for q in QUADRANTS}) == ""


# ------------------------------------------------------- Texte passend zum Profil (E-150)
def test_derivation_explains_profile_and_implementation(project: ProjectPaths) -> None:
    ctx = context_from_env()
    choose_profile(ctx, "offensiv", [], "kompakt")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    at.sidebar.radio[0].set_value("Wie die Gewichte entstehen").run()
    assert not at.exception, at.exception
    html = " ".join(e.proto.body for e in at.get("html"))
    text = html + " ".join(m.value for m in at.markdown)
    assert "Profil Offensiv" in text and "Risikoparität über vier Umfelder" in text
    assert "etwa gleich viel Risiko beitragen" not in text
    assert "jede einzelne ist deshalb klein" not in text
    assert any("angenommene Vorzeichen" in i.value for i in at.info)


# ------------------------------------------------------- Konfiguration (E-151)
def test_wrong_number_in_config_is_reported(project: ProjectPaths) -> None:
    path = project.config / "base.yaml"
    path.write_text(path.read_text().replace("window_months: 60", "window_months: sechzig"))
    with pytest.raises(ValueError, match="window_months muss eine Zahl"):
        load_config(project.config)
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception and any("beschädigt" in e.value for e in at.error)


def test_changed_config_asks_for_a_new_run(project: ProjectPaths) -> None:
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not any("seit dem letzten Datenlauf geändert" in w.value for w in at.warning)
    path = project.config / "base.yaml"
    path.write_text(path.read_text().replace("window_months: 60", "window_months: 72"))
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception
    assert any("seit dem letzten Datenlauf geändert" in w.value for w in at.warning)


def test_commercial_box_stays_open(project: ProjectPaths) -> None:
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    at.sidebar.radio[0].set_value("Daten").run()
    at.toggle(key="commercial_toggle").set_value(True).run()
    assert not at.exception, at.exception
    assert any("Es fehlen noch" in w.value for w in at.warning)
    assert any("Eingeschaltet" in s.value for s in at.success)


def test_reports_use_german_numbers_and_names(project: ProjectPaths) -> None:
    ctx = context_from_env()
    b = ctx.markdown("regime_b_latest.md") or ""
    a = ctx.markdown("regime_a_latest.md") or ""
    assert "Überzeugung" in b and "**0." not in b and "us_cli" not in a and "GLOBAL" not in a
    save_level(ctx.config, project, "ohne")
    view = View.load(snapshot_path(project.reports, "recommend"))
    assert view.values["signals_hash"] == ctx.config.config_hash


def test_validation_report_has_no_internal_names(project: ProjectPaths) -> None:
    from navigator.data.pipeline import run_validation

    text = run_validation(load_config(project.config), project).to_markdown()
    assert "| equity_us |" not in text and "| Aktien USA |" in text and "proxy_start" not in text
