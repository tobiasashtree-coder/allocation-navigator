"""Befunde der dreizehnten Prüfung (E-184 bis E-188)."""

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
from navigator.allocation.portfolio import Portfolio, trade_plan, write_portfolio, write_stamp
from navigator.backtest.run import synthetic_years
from navigator.config import AppConfig, load_config
from navigator.data.own import OwnFileError, _column, parse_day
from navigator.features.debt_stress import component_history
from navigator.monthly import write_monthly_report
from navigator.orders import suspicious_file
from navigator.paths import ProjectPaths
from navigator.settings import EQUITY_SPLITS, apply_settings, settings_file, with_choice

APP = Path(__file__).parents[1] / "src" / "navigator" / "dashboard" / "app.py"
CONFIG = Path(__file__).parents[1] / "config"
ASOF = pd.Timestamp("2026-11-30")
CHOSEN = {"profil": "ausgeglichen", "aktienregionen": "risiko", "makro_einfluss": "ohne"}


@pytest.fixture
def own() -> AppConfig:
    """Eigene Konfiguration: Diese Tests ändern sie."""
    return load_config(CONFIG)


@pytest.fixture
def returns(own: AppConfig) -> pd.DataFrame:
    rng = np.random.default_rng(13)
    names = list(own.universe.enabled_assets())
    size = {"cash": 0.0003, "bond_eur_short": 0.004, "bitcoin": 0.18}
    sd = [size.get(n, 0.015 if n.startswith("bond") else 0.045) for n in names]
    days = pd.date_range(end=ASOF, periods=90, freq="ME")
    return pd.DataFrame(rng.normal(0.003, 1, (90, len(names))) * np.array(sd), days, names)


@pytest.fixture
def project(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> ProjectPaths:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    return ProjectPaths(root, demo=True)


# ------------------------------------------------------------------ Sperren überall gleich (E-184)
@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("frei", ""),
        ("einstellungen", "neu festgelegt"),
        ("wahl", "drei Entscheidungen"),
        ("kurs", "auffälliger Kurs"),
        ("kursliste", "Kursprüfung ist beschädigt"),
        ("alt", "vom 15.10."),
    ],
)
def test_report_and_app_block_for_the_same_reasons(
    project: ProjectPaths, case: str, reason: str
) -> None:
    config = load_config(project.root / "config")
    write_portfolio(project.portfolio, {"equity_us": 80_000.0, "gold": 20_000.0}, config)
    day = "2026-10-15" if case == "alt" else "2099-12-31"
    write_stamp(project.portfolio, pd.Timestamp(day), "EUR")
    text = {"einstellungen": "{kaputt", "wahl": "{}"}.get(case, json.dumps(CHOSEN))
    settings_file(project).write_text(text, encoding="utf-8")
    if case == "kurs":
        found = {"asset": "gold", "month": "2026-10", "value": 0.6, "blocking": True, "reason": "x"}
        suspicious_file(project).write_text(json.dumps([found]), encoding="utf-8")
    if case == "kursliste":
        suspicious_file(project).write_text("{kaputt", encoding="utf-8")
    report = write_monthly_report(apply_settings(config, project), project, None)
    section = report.read_text(encoding="utf-8").split("## Umschichtung")[1].split("## Regime")[0]
    assert ("| Klasse | Aktion |" in section) is (case == "frei"), section
    assert reason in section
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception
    labels = [b.label for b in at.button]
    assert ("Alles ausgeführt: Portfolio aktualisieren" in labels) is (case == "frei")


# ------------------------------------------------------------------ Ein- und Auszahlungen (E-185)
@pytest.mark.parametrize("split", list(EQUITY_SPLITS))
@pytest.mark.parametrize("amount", [-90_000.0, -20_000.0, -500.0, 500.0, 20_000.0, 300_000.0])
def test_flows_add_up_and_move_towards_the_target(
    own: AppConfig, returns: pd.DataFrame, split: str, amount: float
) -> None:
    config = with_choice(own, "wachstum", [], split)
    target = profile_base(returns, config).weights
    rng = np.random.default_rng(3)
    names = list(own.universe.enabled_assets())
    for world in (0.0, 0.5):
        rest = pd.Series(rng.dirichlet(np.full(len(names), 0.4)), index=names) * (1 - world)
        mix = pd.Series(config.base.equity_mix, dtype=float)
        weights = rest.add(world * mix / mix.sum(), fill_value=0.0)
        held = Portfolio(weights, 100_000.0, world=world)
        table = flow_orders(held, target, amount, config)
        assert float(table["Betrag"].sum()) == pytest.approx(amount, abs=0.01)
        assert (np.sign(table["Betrag"]) * np.sign(amount) >= 0).all(), "nur eine Richtung"
        assert float(table["Neu"].sum()) == pytest.approx(1.0)
        assert (table["Neu"] >= -1e-9).all(), "mehr verkauft als vorhanden"
        after = 100_000.0 + amount
        before = (table["Ziel"] * after - table["Ist"] * 100_000.0).abs()
        gap = ((table["Ziel"] - table["Neu"]) * after).abs()
        assert (gap <= before + 0.01).all(), "eine Position entfernt sich vom Ziel"


def test_flow_needs_amounts_and_money(own: AppConfig, returns: pd.DataFrame) -> None:
    target = profile_base(returns, own).weights
    with pytest.raises(ValueError, match="Beträge"):
        flow_orders(Portfolio(target, None), target, 100.0, own)
    with pytest.raises(ValueError, match="Auszahlung"):
        flow_orders(Portfolio(target, 1000.0), target, -1000.0, own)


# ------------------------------------------------------------------ Umschichtung (E-186)
def test_no_transition_choice_when_nothing_remains(own: AppConfig, returns: pd.DataFrame) -> None:
    """Bleibt nach dem Schritt nur ein Rest unter der Schwelle, bremst die Grenze nicht."""
    target = profile_base(returns, own).weights
    rng = np.random.default_rng(1)
    seen = 0
    for _ in range(150):
        noise = pd.Series(rng.normal(0, 0.03, len(target)), index=target.index)
        held = (target + noise).clip(lower=0.0)
        plan = trade_plan(Portfolio(held / held.sum(), 1e5), target, own, ASOF)
        rest = float((plan.table["Neu"] - plan.table["Ziel"]).abs().max())
        assert plan.capped is (plan.capped and rest >= 0.02 - 1e-9)
        assert not (plan.arrival is not None and plan.arrival == ASOF + pd.offsets.QuarterEnd(0))
        seen += plan.needed
    assert seen > 50


def test_banned_region_leaves_with_the_world_fund(own: AppConfig, returns: pd.DataFrame) -> None:
    rng = np.random.default_rng(6)
    names = list(own.universe.enabled_assets())
    for region in own.base.equity_mix:
        for split in ("risiko", "markt", "einfach", "kompakt"):
            config = with_choice(own, "wachstum", [region], split)
            target = profile_base(returns, config).weights
            for _ in range(6):
                world = float(rng.uniform(0.002, 0.8))
                rest = pd.Series(rng.dirichlet(np.full(len(names), 0.3)), index=names)
                held = unbundle_world(pd.Series({WORLD: world}), config)
                weights = (rest * (1 - world)).add(held, fill_value=0.0)
                table = trade_plan(Portfolio(weights, 1e5, world=world), target, config, ASOF).table
                assert abs(float(table["Änderung"].sum())) < 1e-9
                assert (table["Neu"] >= -1e-9).all()
                assert float(table["Neu"].get(WORLD, 0.0)) < 1e-9
                assert float(table["Neu"].get(region, 0.0)) < 1e-9


# ------------------------------------------------------------------ Daten (E-187, E-188)
def test_day_formats() -> None:
    wanted = pd.Timestamp("2026-11-30")
    for text in ("30.11.2026", "30.11.26", "2026-11-30", "2026-11-30 00:00:00", "30/11/2026"):
        assert parse_day(text) == wanted, text
    assert parse_day("11/30/2026") == wanted
    for text in ("01/11/2026", "Nov 2026", "", "31.02.2026"):
        with pytest.raises(ValueError):
            parse_day(text)


def test_two_columns_for_one_class_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "alle.csv"
    path.write_text("Datum;Gold EUR;DE000A0S9GB0 USD\n30.11.2026;1;2\n", encoding="utf-8")
    known = {"gold": "gold", "de000a0s9gb0": "gold"}
    with pytest.raises(OwnFileError, match="Zwei Spalten"):
        _column(path, "gold", known)


def test_synthetic_years_come_from_the_data() -> None:
    days = pd.date_range("1992-12-31", periods=24, freq="ME")
    segment = pd.DataFrame(
        {"bond_corp_ig": ["synth_baa"] * 10 + ["vficx"] * 14, "gold": ["fix"] * 24}, index=days
    )
    assert synthetic_years(segment) == {"bond_corp_ig": 1993}


def test_reference_data_never_fills_recent_years() -> None:
    """Auch wenn JST früher bekannt ist als die laufenden Reihen, zählen neue Jahre nur dort."""
    years = pd.date_range("1960-12-31", "2019-12-31", freq="YE")
    recent = years[(years >= "1990-12-31") & (years < "2019-12-31")]
    data = {
        "credit_private": pd.Series(np.linspace(50, 100, len(recent)), recent),
        "debt_fred": pd.Series(60.0, recent),
        "jst_tloans": pd.Series(np.linspace(10, 900, len(years)), years),
        "jst_gdp": pd.Series(100.0, years),
        "jst_debtgdp": pd.Series(20.0, years),
    }
    out = component_history(data)
    assert out["debt_gdp"].dropna().index[-1] == recent[-1], "kein JST-Wert für 2019"
    assert out["private_credit_gap"].dropna().index[-1] == recent[-1]
    assert out.loc["1965-12-31", "debt_gdp"] == 20.0, "die Historie bleibt"
