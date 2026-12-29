"""Regressionstests zu den Befunden der fünften Prüfung (E-140 bis E-146)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from navigator.allocation.base import (
    WORLD,
    WORLD_NAME,
    bundle_world,
    position_count,
    unbundle_world,
)
from navigator.allocation.chain import CAP_TOLERANCE, rebalance_core
from navigator.allocation.portfolio import (
    Portfolio,
    parse_number,
    portfolio_from_values,
    read_portfolio,
    record_trades,
    trade_plan,
)
from navigator.config import AppConfig, load_config
from navigator.dashboard.data import (
    action_plan,
    choose_profile,
    confirm_plan,
    context_from_env,
    implementation_facts,
    portfolio_frame,
    save_portfolio,
)
from navigator.data.own import FOLDER, OwnFileError, missing_own, read_own, template
from navigator.monthly import run_monthly
from navigator.paths import ProjectPaths
from navigator.regimes.compare import since
from navigator.reporting.views import View, snapshot_path
from navigator.settings import (
    apply_settings,
    save_commercial,
    save_profile,
    settings_file,
    settings_problem,
    with_choice,
    without_private_sources,
)
from navigator.setup_app import restore_config

ROOT = Path(__file__).parents[1]
APP = ROOT / "src" / "navigator" / "dashboard" / "app.py"
NOVEMBER, DECEMBER = pd.Timestamp("2026-11-30"), pd.Timestamp("2026-12-31")


@pytest.fixture
def project(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> ProjectPaths:
    """Eigene Kopie des Demo-Projekts, auf die auch das Dashboard zeigt."""
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    return ProjectPaths(root, demo=True)


# ------------------------------------------------------- Vorgaben zuerst (E-140)
def test_excluded_assets_are_sold_first_and_completely(config: AppConfig) -> None:
    """Bitcoin ausgeschlossen, 50.000 Bitcoin und 50.000 Gold: Bitcoin geht ganz, Gold gar nicht."""
    custom = with_choice(config, "ausgeglichen", ["bitcoin"], "risiko")
    target = pd.Series({"gold": 0.1, "equity_us": 0.4, "bond_us_long": 0.5})
    held = portfolio_from_values({"bitcoin": 50_000.0, "gold": 50_000.0})
    plan = trade_plan(held, target, custom, NOVEMBER)
    assert plan.table.loc["bitcoin", "Neu"] == pytest.approx(0.0)
    assert plan.table.loc["gold", "Neu"] == pytest.approx(0.5)
    assert plan.table.index[0] == "bitcoin", "Pflichtverkauf steht oben"
    assert plan.urgent and "ausgeschlossen" in plan.violations[0]
    assert plan.table["Betrag"].sum() == pytest.approx(0.0, abs=1e-6)


def test_cap_breach_is_corrected_beyond_the_limit(config: AppConfig) -> None:
    target = pd.Series({"bitcoin": 0.02, "equity_us": 0.98})
    plan = trade_plan(
        portfolio_from_values({"bitcoin": 40.0, "equity_us": 60.0}), target, config, NOVEMBER
    )
    assert plan.table.loc["bitcoin", "Neu"] == pytest.approx(0.02)
    assert "Obergrenze" in plan.violations[0]


def test_rebalance_with_caps_keeps_all_promises() -> None:
    rng = np.random.default_rng(7)
    is_cash = np.arange(8) == 7
    for _ in range(300):
        current, target = rng.dirichlet(np.ones(8)), rng.dirichlet(np.ones(8))
        caps = np.maximum(target, 0.15)
        new = rebalance_core(current, target, caps, 0.02, 0.2, is_cash)
        assert new.sum() == pytest.approx(1.0) and (new >= -1e-12).all()
        assert (np.abs(target - new) <= np.abs(target - current) + 1e-12).all()
        assert (new <= caps + CAP_TOLERANCE + 1e-9).all(), "keine Obergrenze bleibt verletzt"


# ------------------------------------------------------- Quartalsgrenze (E-141)
def test_turnover_limit_holds_across_months(config: AppConfig, tmp_path: Path) -> None:
    """Drei Umschichtungen in einem Quartal verkaufen zusammen höchstens 20 %."""
    target = pd.Series({"equity_us": 0.1, "gold": 0.9})
    held = pd.Series({"equity_us": 1.0, "gold": 0.0})
    path, sold = tmp_path / "umschichtungen.json", 0.0
    for month in ("2026-10-31", "2026-11-30", "2026-12-31"):
        stamp = pd.Timestamp(month)
        trades = json.loads(path.read_text()) if path.exists() else []
        plan = trade_plan(Portfolio(held, 1.0, trades=trades), target, config, stamp)
        if plan.needed:
            record_trades(path, stamp, plan.turnover)
            sold += plan.turnover
            held = plan.table["Neu"]
        else:
            assert plan.message.startswith("Für dieses Quartal erledigt")
    assert sold == pytest.approx(0.2)
    trades = json.loads(path.read_text())
    later = trade_plan(
        Portfolio(held, 1.0, trades=trades), target, config, pd.Timestamp("2027-01-31")
    )
    assert later.turnover == pytest.approx(0.2), "im neuen Quartal geht es weiter"


def test_between_quarters_nothing_is_urgent(config: AppConfig) -> None:
    target = pd.Series({"equity_us": 0.4, "gold": 0.6})
    held = portfolio_from_values({"equity_us": 50.0, "gold": 50.0})
    calm = trade_plan(held, target, config, NOVEMBER)
    assert calm.needed and not calm.urgent and calm.message.startswith("Vorgemerkt")
    due = trade_plan(held, target, config, DECEMBER)
    assert due.urgent and due.message.startswith("Handlungsbedarf")


def test_confirmed_trades_update_the_portfolio(project: ProjectPaths) -> None:
    ctx = context_from_env()
    frame, _ = portfolio_frame(ctx)
    frame.loc["equity_us", "Betrag"] = 100_000.0
    save_portfolio(ctx, frame)
    rec = ctx.view("recommend")
    assert rec is not None
    plan = action_plan(ctx, rec, "ab")
    assert plan is not None and plan.needed
    confirm_plan(ctx, rec, plan)
    held = read_portfolio(project.portfolio, ctx.config)
    assert held.total == pytest.approx(100_000.0, abs=0.1)
    assert held.weights["equity_us"] == pytest.approx(plan.table.loc["equity_us", "Neu"], abs=1e-6)
    after = action_plan(ctx, rec, "ab")
    assert after is not None and not after.needed
    assert after.message.startswith("Für dieses Quartal erledigt")


# ------------------------------------------------------- Kompakt (E-142)
def test_world_fund_roundtrip_and_exclusion(config: AppConfig) -> None:
    compact = with_choice(config, "ausgeglichen", [], "kompakt")
    split = unbundle_world(pd.Series({WORLD: 0.5, "gold": 0.5}), compact)
    assert split["equity_us"] == pytest.approx(0.31) and WORLD not in split.index
    assert bundle_world(split, compact)[WORLD] == pytest.approx(0.5)
    without = with_choice(config, "ausgeglichen", ["equity_em"], "kompakt")
    assert WORLD not in bundle_world(split.drop("equity_em"), without).index


def test_compact_has_few_positions(project: ProjectPaths) -> None:
    ctx = context_from_env()
    counts = implementation_facts(ctx)
    assert counts["kompakt"].count <= 8 < counts["risiko"].count
    choose_profile(ctx, "ausgeglichen", [], "kompakt")
    rec = ctx.view("recommend")
    assert rec is not None
    weights = rec.tables["targets"]["ab"]
    assert position_count(weights, ctx.config) == counts["kompakt"].count
    assert weights.sum() == pytest.approx(1.0)
    frame, _ = portfolio_frame(ctx)
    assert WORLD in frame.index and "equity_us" not in frame.index
    frame.loc[WORLD, "Betrag"], frame.loc["cash", "Betrag"] = 60_000.0, 40_000.0
    save_portfolio(ctx, frame)
    plan = action_plan(ctx, rec, "ab")
    assert plan is not None and plan.table.loc[WORLD, "Klasse"] == WORLD_NAME
    assert "Vier Regionen in einem Fonds" in (ctx.markdown("monthly_latest.md") or "")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception, at.exception


# ------------------------------------------------------- Kaputte Dateien (E-143)
def test_broken_settings_are_reported_and_kept(project: ProjectPaths) -> None:
    config = load_config(project.config)
    settings_file(project).write_text("{kaputt", encoding="utf-8")
    assert settings_problem(project)
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception and any("nicht lesbar" in e.value for e in at.error)
    save_profile(config, project, "defensiv", ["bitcoin"])
    assert settings_problem(project) is None
    assert settings_file(project).with_suffix(".defekt.json").read_text() == "{kaputt"
    assert apply_settings(config, project).base.profile == "defensiv"


def test_broken_config_can_be_restored(project: ProjectPaths) -> None:
    path = project.config / "base.yaml"
    path.write_text("method: [", encoding="utf-8")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception and any("beschädigt" in e.value for e in at.error)
    next(b for b in at.button if "wiederherstellen" in b.label).click().run()
    assert not at.exception, at.exception
    assert load_config(project.config).base.profile == "ausgeglichen"
    assert list(project.config.glob("base.eigene-*.bak"))
    assert restore_config(project.root, ROOT) == []


# ------------------------------------------------------- Gewerbliche Nutzung (E-144)
def test_commercial_mode_uses_only_own_prices(project: ProjectPaths) -> None:
    config = load_config(project.config)
    save_commercial(project, True)
    active = apply_settings(config, project)
    assert not active.sources.sources["yfinance"].enabled
    assert active.sources.sources["fred"].enabled
    assert "aqr_tsmom" not in active.sources.sources["static"].options["datasets"]
    assert config.sources.sources["yfinance"].enabled, "Vorlage bleibt unverändert"
    run = run_monthly(active, project, NOVEMBER, 5)
    assert run.steps[0].status == "Fehler" and "eigenen Dateien" in run.steps[0].message
    save_commercial(project, False)
    assert apply_settings(config, project).sources.sources["yfinance"].enabled


def test_commercial_run_with_shared_file(project: ProjectPaths) -> None:
    """Mit alle.csv und dem Aktienindex entsteht eine Empfehlung ohne private Quellen."""
    save_commercial(project, True)
    config = apply_settings(load_config(project.config), project)
    folder = project.static / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    lines = template(config, NOVEMBER).splitlines()
    rng = np.random.default_rng(3)
    count = lines[0].count(";")
    level, out = np.full(count, 100.0), [lines[0]]
    for line in lines[1:]:
        level = level * (1 + rng.normal(0.004, 0.02, count))
        out.append(line.split(";")[0] + ";" + ";".join(f"{x:.4f}".replace(".", ",") for x in level))
    (folder / "alle.csv").write_text("\n".join(out), encoding="utf-8")
    days = pd.bdate_range("1990-01-01", NOVEMBER)
    index = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, len(days))))
    rows = [f"{d:%Y-%m-%d};{x:.4f}" for d, x in zip(days, index, strict=True)]
    (folder / "us_equity_price.csv").write_text("Datum;USD\n" + "\n".join(rows), encoding="utf-8")
    assert missing_own(config, project.static) == []
    shutil.rmtree(project.raw)
    shutil.rmtree(project.processed)
    run = run_monthly(config, project, NOVEMBER, 5)
    assert run.succeeded("Empfehlung"), [(s.name, s.message) for s in run.steps]
    assert not (project.raw / "yfinance").exists(), "Yahoo wurde nicht gefragt"


def test_shared_file_errors_are_plain(config: AppConfig, tmp_path: Path) -> None:
    folder = tmp_path / FOLDER
    folder.mkdir()
    (folder / "alle.csv").write_text("Datum;gold;equity_us EUR\n31.10.2026;1;2\n30.11.2026;1;3\n")
    found = read_own(tmp_path, "equity_us")
    assert found is not None and found[1] == "EUR" and list(found[0]) == [2.0, 3.0]
    with pytest.raises(OwnFileError, match="Währung"):
        read_own(tmp_path, "gold")
    assert read_own(tmp_path, "reits") is None


def test_private_sources_are_all_marked(config: AppConfig) -> None:
    """Jede Quelle mit einer Lizenz nur für private Nutzung bleibt im gewerblichen Betrieb aus."""
    active = without_private_sources(config)
    for name, source in active.sources.sources.items():
        text = source.license.lower()
        if "nur private" in text or "nur für private" in text or "by-nc" in text:
            assert not source.enabled, name


# ------------------------------------------------------- Methode B, Eingaben
def test_since_uses_only_the_past() -> None:
    index = pd.date_range("2026-01-31", periods=6, freq="ME")
    labels = pd.Series(["a", "b", "b", "b", "a", "a"], index=index)
    assert since(labels, index[3]) == index[1]
    assert since(labels, index[5]) == index[4]
    assert since(labels, index[0]) == index[0]


def test_reason_names_the_memory_of_the_model(project: ProjectPaths) -> None:
    text = context_from_env().markdown("regime_b_latest.md") or ""
    assert "Gedächtnis des Modells" in text and "zurzeit am wahrscheinlichsten" in text


@pytest.mark.parametrize("text", ["250000 EUR", "250.000 €", "EUR 250.000", "250000eur"])
def test_amount_with_currency(text: str) -> None:
    assert parse_number(text) == 250_000.0


def test_snapshot_names_confirmed_environment(project: ProjectPaths) -> None:
    view = View.load(snapshot_path(project.reports, "recommend"))
    assert view.values["confirmed"]
