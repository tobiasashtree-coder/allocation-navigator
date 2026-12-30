"""Befunde der vierzehnten Prüfung (E-189 bis E-193)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from navigator.allocation.base import WORLD, profile_base, unbundle_world
from navigator.allocation.flows import flow_orders
from navigator.allocation.portfolio import Portfolio, read_portfolio, trade_plan
from navigator.allocation.profile import (
    FUND_COSTS,
    PREMIUM_PLAIN,
    careful_premium,
    expected_range,
    profile_statistics,
)
from navigator.backtest.metrics import drawdowns, metrics
from navigator.config import AppConfig, load_config
from navigator.mandates import (
    MandateError,
    active_name,
    create,
    mandates,
    rename,
    select,
    with_active,
)
from navigator.monthly import data_notes, write_monthly_report
from navigator.paths import ProjectNotFoundError, ProjectPaths, project_paths
from navigator.settings import EQUITY_SPLITS, save_commercial, settings_file, with_choice

APP = Path(__file__).parents[1] / "src" / "navigator" / "dashboard" / "app.py"
CONFIG = Path(__file__).parents[1] / "config"
ASOF = pd.Timestamp("2026-11-30")


@pytest.fixture
def own() -> AppConfig:
    """Eigene Konfiguration: Diese Tests ändern sie."""
    return load_config(CONFIG)


@pytest.fixture
def returns(own: AppConfig) -> pd.DataFrame:
    rng = np.random.default_rng(14)
    names = list(own.universe.enabled_assets())
    size = {"cash": 0.0003, "bond_eur_short": 0.004, "bitcoin": 0.18}
    sd = [size.get(n, 0.015 if n.startswith("bond") else 0.045) for n in names]
    days = pd.date_range(end=ASOF, periods=90, freq="ME")
    return pd.DataFrame(rng.normal(0.003, 1, (90, len(names))) * np.array(sd), days, names)


# ------------------------------------------------------------------ Rückgang (E-189)
def test_drawdown_counts_losses_at_the_start() -> None:
    days = pd.date_range("2008-01-31", periods=24, freq="ME")
    r = pd.Series([-0.10, -0.05] + [0.01] * 22, index=days)
    wanted = 0.9 * 0.95 - 1
    assert drawdowns(r).min() == pytest.approx(wanted)
    cash = pd.Series(0.0, index=days)
    assert metrics(r, cash)["Max. Drawdown"] == pytest.approx(wanted)
    assert profile_statistics(r, cash)["Größter Verlust"] == pytest.approx(wanted)


# ------------------------------------------------------------------ Weltfonds (E-190)
@pytest.mark.parametrize("split", list(EQUITY_SPLITS))
def test_no_order_goes_beyond_the_target(own: AppConfig, returns: pd.DataFrame, split: str) -> None:
    """Auch mit ausgeschlossener Region kauft und verkauft kein Auftrag über das Ziel hinaus."""
    rng = np.random.default_rng(2)
    names = list(own.universe.enabled_assets())
    minimum = float(own.base.outputs["target_weights"]["min_trade_pp"]) / 100
    for barred in ([], ["equity_em"], ["equity_us"], ["equity_japan", "gold"]):
        config = with_choice(own, "ausgeglichen", barred, split)
        target = profile_base(returns, config).weights
        for world in (0.003, 0.2, 0.6, 1.0):
            rest = pd.Series(rng.dirichlet(np.full(len(names), 0.3)), index=names)
            held = unbundle_world(pd.Series({WORLD: world}), config)
            weights = (rest * (1 - world)).add(held, fill_value=0.0)
            for quarter in range(5):
                plan = trade_plan(
                    Portfolio(weights, 1e5, world=world),
                    target,
                    config,
                    ASOF + pd.offsets.QuarterEnd(quarter + 1),
                )
                table = plan.table
                assert abs(float(table["Änderung"].sum())) < 1e-9
                assert (table["Neu"] >= -1e-9).all()
                if barred and world > 5e-5 and quarter == 0:
                    assert float(table["Neu"].get(WORLD, 0.0)) == pytest.approx(0.0, abs=1e-9)
                orders = table[table["Änderung"].abs() > 5e-5].drop(index="cash", errors="ignore")
                over = np.sign(orders["Änderung"]) * (orders["Neu"] - orders["Ziel"])
                assert (over <= minimum + 1e-9).all(), (
                    split,
                    barred,
                    world,
                    over.idxmax(),
                )
                after = unbundle_world(table["Neu"].astype(float).clip(lower=0.0), config)
                world = float(table["Neu"].get(WORLD, 0.0))
                weights = after


def test_excluded_region_texts_fit(own: AppConfig, returns: pd.DataFrame) -> None:
    for split in ("risiko", "kompakt"):
        config = with_choice(own, "ausgeglichen", ["equity_em"], split)
        target = profile_base(returns, config).weights
        held = unbundle_world(pd.Series({WORLD: 1.0}), config)
        portfolio = Portfolio(held, 1e5, world=1.0)
        plan = trade_plan(portfolio, target, config, ASOF)
        text = " ".join([*plan.violations, *plan.notes])
        assert "Schwellenländer" in text and "ganz verkauft" in text
        assert "Kompakt" not in text and "einen Teil des Fonds" not in text
        assert float(plan.table.loc[WORLD, "Ziel"]) == 0.0
        flow = flow_orders(portfolio, target, -10_000.0, config)
        assert float(flow["Ziel"].get(WORLD, 0.0)) == 0.0


def test_world_fund_orders_respect_the_minimum(own: AppConfig, returns: pd.DataFrame) -> None:
    """Auch nach der Kürzung auf die Umschlaggrenze bleiben keine Kleinstaufträge."""
    target = profile_base(returns, own).weights
    held = unbundle_world(pd.Series({WORLD: 1.0}), own)
    table = trade_plan(Portfolio(held, 1e5, world=1.0), target, own, ASOF).table
    change = table["Änderung"].abs()
    regions = [a for a in own.base.equity_mix if change[a] > 5e-5]
    assert (change[regions] >= 0.005 - 1e-9).all()


# ------------------------------------------------------------------ Erwartung (E-191)
def test_careful_expectation_without_bitcoin_and_after_costs() -> None:
    table = pd.DataFrame(
        {"Vorsprung vor Geldmarkt": [0.034], PREMIUM_PLAIN: [0.030]}, index=["ausgeglichen"]
    )
    assert careful_premium(table, "ausgeglichen") == 0.030
    assert careful_premium(table.drop(columns=PREMIUM_PLAIN), "ausgeglichen") == 0.034
    low, high = expected_range(0.030, 0.02)
    assert low == pytest.approx(0.035 - FUND_COSTS) and high == pytest.approx(0.05 - FUND_COSTS)


# ------------------------------------------------------------------ Mandate (E-192)
def test_mandates_are_separate(tmp_path: Path) -> None:
    paths = ProjectPaths(tmp_path)
    paths.reports.mkdir(parents=True)
    (paths.reports / "recommend.md").write_text("x", encoding="utf-8")
    paths.portfolio.write_text("Klasse;Betrag\nGold;1\n", encoding="utf-8")
    save_commercial(paths, True)
    assert mandates(paths) == {"": "Hauptdepot"} and active_name(paths) == ""
    first = create(paths, "  Stiftung   Muster ")
    now = with_active(paths)
    assert now.mandate == first and active_name(now) == "Stiftung Muster"
    assert now.data == paths.data and now.portfolio != paths.portfolio
    assert not now.portfolio.exists() and (now.reports / "recommend.md").exists()
    kept = json.loads(settings_file(now).read_text(encoding="utf-8"))
    assert kept == {"gewerblich": True}, "nur die Art der Nutzung wird übernommen"
    for wrong in ("", " " * 5, "x" * 41, "stiftung muster", "hauptdepot"):
        with pytest.raises(MandateError):
            create(paths, wrong)
    rename(now, "Stiftung A")
    assert create(now, "../../böse") == "m2", "der Name wird nie zum Ordnernamen"
    assert sorted(p.name for p in (tmp_path / "mandate").iterdir()) == ["m1", "m2"]
    select(paths, "")
    assert with_active(paths).mandate == ""
    (tmp_path / "mandate.json").write_text("{kaputt", encoding="utf-8")
    assert set(mandates(paths)) == {"", "m1", "m2"}, "beschädigte Liste: Ordner zählen"


def test_unknown_mandate_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("NAVIGATOR_MANDATE", "../x")
    with pytest.raises(ProjectNotFoundError):
        project_paths(tmp_path)
    monkeypatch.setenv("NAVIGATOR_MANDATE", "m3")
    assert project_paths(tmp_path).home == tmp_path / "mandate" / "m3"


def test_app_switches_mandates(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    paths = ProjectPaths(root, demo=True)
    chosen = {"profil": "ausgeglichen", "aktienregionen": "risiko", "makro_einfluss": "ohne"}
    settings_file(paths).write_text(json.dumps(chosen), encoding="utf-8")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    at.text_input(key="mandate_name").set_value("Stiftung").run()
    at.button(key="mandate_new").click().run()
    assert not at.exception, at.exception
    assert with_active(paths).mandate == "m1"
    assert any("Drei Entscheidungen" in m.value for m in at.markdown), "eigene Startauswahl"
    box = next(s for s in at.selectbox if s.label == "Mandat")
    box.set_value("").run()
    assert not at.exception, at.exception
    assert with_active(paths).mandate == ""
    assert not any("Drei Entscheidungen" in m.value for m in at.markdown)
    second = ProjectPaths(root, demo=True, mandate="m1")
    text = write_monthly_report(load_config(root / "config"), second, None).read_text("utf-8")
    assert "**Mandat:** Stiftung" in text


# ------------------------------------------------------------------ Kleines (E-193)
def test_weights_that_do_not_add_up_are_reported(own: AppConfig, tmp_path: Path) -> None:
    path = tmp_path / "portfolio.csv"
    path.write_text("Klasse;Gewicht\nGold;60\nAktien USA;30\n", encoding="utf-8")
    assert any("90,0 statt 100" in n for n in read_portfolio(path, own).notes)
    for good in ("Gold;60\nAktien USA;40", "Gold;0,6\nAktien USA;0,4"):
        path.write_text(f"Klasse;Gewicht\n{good}\n", encoding="utf-8")
        assert not read_portfolio(path, own).notes


def test_notes_name_missing_sources() -> None:
    from navigator.data.pipeline import FetchResult

    row = FetchResult("asset.x", "price", "fehlgeschlagen")
    row.message = "keine nutzbare Quelle (tiingo: aus)"
    assert "ohne nutzbare Quelle 1" in data_notes([row], [])
