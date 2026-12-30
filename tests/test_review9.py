"""Befunde der neunten Prüfung (E-165 bis E-167)."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from navigator.allocation.base import profile_base
from navigator.allocation.chain import build_target
from navigator.allocation.portfolio import (
    Portfolio,
    PortfolioError,
    parse_number,
    read_portfolio,
    record_trades,
    trade_plan,
)
from navigator.allocation.quotas import TOLERANCE, group_bounds, group_totals, quota_problem
from navigator.config import QUADRANTS, AppConfig
from navigator.dashboard.data import parse_quotas
from navigator.orders import suspicious_file, suspicious_unreadable
from navigator.paths import ProjectPaths
from navigator.reporting.views import (
    REFERENCE_BACKTEST,
    REFERENCE_GAP,
    REFERENCE_P,
    REFERENCE_PROFILES,
)
from navigator.settings import EQUITY_SPLITS, with_choice

APP = Path(__file__).parents[1] / "src" / "navigator" / "dashboard" / "app.py"
ASOF = pd.Timestamp("2026-11-30")


@pytest.fixture(name="config")
def own_config(config: AppConfig) -> AppConfig:
    """Eigene Kopie: Diese Tests ändern die Konfiguration."""
    return config.model_copy(deep=True)


@pytest.fixture
def returns(config: AppConfig) -> pd.DataFrame:
    rng = np.random.default_rng(9)
    names = list(config.universe.enabled_assets())
    size = np.array([0.0003 if n == "cash" else 0.01 + 0.002 * i for i, n in enumerate(names)])
    days = pd.date_range(end=ASOF, periods=90, freq="ME")
    return pd.DataFrame(rng.normal(0.003, 1, (90, len(names))) * size, days, names)


def _random_choice(config: AppConfig, rng: np.random.Generator) -> AppConfig | None:
    """Zufällige, vom Programm angenommene Auswahl aus Profil, Umsetzung, Ausschlüssen, Quoten."""
    names = [a for a in config.universe.enabled_assets() if a != "cash"]
    exclude = [str(x) for x in rng.choice(names, rng.integers(0, 6), replace=False)]
    groups = ["Aktien", "Anleihen", "Sachwerte", "Diversifikatoren", "Liquidität"]
    quotas = {}
    for group in rng.choice(groups, rng.integers(1, 4), replace=False):
        low, high = sorted(rng.integers(0, 101, 2) / 100)
        quotas[str(group)] = (float(low), float(high)) if rng.random() < 0.5 else (0.0, float(high))
    try:
        return with_choice(
            config,
            str(rng.choice(list(config.base.profiles))),
            exclude,
            str(rng.choice(list(EQUITY_SPLITS))),
            None,
            quotas,
        )
    except ValueError:
        return None


def test_random_choices_never_break_a_rule(config: AppConfig, returns: pd.DataFrame) -> None:
    """Angenommene Eingaben halten jede Grenze: im Ziel und nach der Auftragsliste (E-165)."""
    rng = np.random.default_rng(1)
    seen = 0
    while seen < 250:
        chosen = _random_choice(config, rng)
        if chosen is None:
            continue
        try:
            base = profile_base(returns, chosen)
        except ValueError as exc:
            assert "Quoten" in str(exc)
            continue
        seen += 1
        probs = pd.Series(rng.dirichlet(np.ones(4)), index=list(QUADRANTS))
        target = build_target(base, chosen, probs, 1.0, None, 2.0)
        assert all(target.checks.values()), (chosen.base.quotas, chosen.base.exclude, target.checks)
        assert target.weights.get("bitcoin", 0.0) <= 0.03 + 1e-9

        names = list(chosen.universe.enabled_assets())
        held = pd.Series(rng.dirichlet(np.full(len(names), 0.3)), index=names)
        plan = trade_plan(Portfolio(held, 100_000.0), target.weights, chosen, ASOF)
        t = plan.table
        assert t["Neu"].sum() == pytest.approx(1.0) and t["Neu"].min() >= -1e-9
        gap = t["Ziel"] - t["Ist"]
        assert (t["Änderung"] * gap >= -1e-9).all(), "keine Klasse entfernt sich vom Ziel"
        assert (t["Änderung"].abs() <= gap.abs() + 1e-9).all(), "keine überspringt es"
        after = t["Neu"].drop("equity_world", errors="ignore")
        totals = group_totals(after, chosen)
        totals["Aktien"] = totals.get("Aktien", 0.0) + float(t["Neu"].get("equity_world", 0.0))
        for name, (low, high) in group_bounds(chosen).items():
            value = float(totals.get(name, 0.0))
            assert low - TOLERANCE - 1e-6 <= value <= high + TOLERANCE + 1e-6, (name, value)


def test_minimum_beyond_the_bitcoin_cap_is_refused(config: AppConfig) -> None:
    with pytest.raises(ValueError, match="Bitcoin"):
        with_choice(
            config, "ausgeglichen", ["trend"], "kompakt", None, {"Diversifikatoren": (0.1, 1.0)}
        )
    assert "Höchstwert" in str(quota_problem(config, {"Fremdwährung": (0.6, 1.0)}))


def test_missing_minimum_is_bought_first(config: AppConfig) -> None:
    """Fall des Prüfers: Anleihen unter dem Minimum dürfen nicht noch verkauft werden."""
    config.base.quotas = {"Anleihen": (0.5, 1.0)}
    target = pd.Series(
        {"equity_us": 0.1, "bond_eur_long": 0.1, "bond_corp_ig": 0.45, "gold": 0.2, "reits": 0.15}
    )
    held = Portfolio(pd.Series({"equity_us": 0.7, "bond_eur_long": 0.3}), 100_000.0)
    plan = trade_plan(held, target, config, pd.Timestamp("2026-12-31"))
    bonds = plan.table["Neu"][["bond_eur_long", "bond_corp_ig"]].sum()
    assert bonds >= 0.5 - TOLERANCE - 1e-9
    assert any("alle Quoten eingehalten" in n for n in plan.notes)


def test_quota_input_is_checked() -> None:
    def table(low: str, high: str) -> pd.DataFrame:
        return pd.DataFrame([{"Gruppe": "Aktien", "mindestens %": low, "höchstens %": high}])

    assert parse_quotas(table("", "30")) == {"Aktien": (0.0, 0.3)}
    for low, high in (("", "150"), ("120", ""), ("50", "20")):
        with pytest.raises(ValueError, match="Aktien"):
            parse_quotas(table(low, high))


def test_currency_quota_looks_at_the_holdings(config: AppConfig) -> None:
    config.base.quotas = {"Fremdwährung": (0.0, 0.3)}
    held = Portfolio(pd.Series({"equity_us": 1.0}), 1000.0)
    plan = trade_plan(held, pd.Series({"equity_us": 1.0}), config, ASOF)
    assert any("Fremdwährung" in n for n in plan.notes)


@pytest.mark.parametrize("text", ["12.34.5630.000,50", "1.23,5", "1,234.567,8"])
def test_misplaced_separators_are_refused(text: str) -> None:
    with pytest.raises(ValueError, match="keine Zahl"):
        parse_number(text)


def test_number_formats_still_work() -> None:
    assert parse_number("1.234.567,89") == 1234567.89
    assert parse_number("1,234,567.89") == 1234567.89
    assert parse_number("1.234,5") == 1234.5


def test_damaged_trade_history_is_reported(config: AppConfig, tmp_path: Path) -> None:
    (tmp_path / "portfolio.csv").write_text("Klasse;Betrag\nAktien USA;70000\nGold;30000\n")
    history = tmp_path / "umschichtungen.json"
    history.write_text("kaputt")
    held = read_portfolio(tmp_path / "portfolio.csv", config)
    assert held.trades_broken == "umschichtungen.json"
    target = pd.Series({"equity_us": 0.3, "gold": 0.7})
    plan = trade_plan(held, target, config, ASOF)
    assert plan.turnover == 0 and any("beschädigt" in n for n in plan.notes)
    record_trades(history, ASOF, 0.1)
    assert (tmp_path / "umschichtungen.defekt.json").exists()
    assert read_portfolio(tmp_path / "portfolio.csv", config).trades[0]["verkauft"] == 0.1
    with pytest.raises(PortfolioError):
        history.write_text("[1]")
        record_trades(history, ASOF, 0.1)
        history.write_text("[1]")
        read_portfolio(tmp_path / "fehlt.csv", config)


def test_damaged_price_alerts_are_reported(tmp_path: Path) -> None:
    paths = ProjectPaths(tmp_path)
    assert not suspicious_unreadable(paths)
    suspicious_file(paths).parent.mkdir(parents=True, exist_ok=True)
    suspicious_file(paths).write_text("[]")
    assert not suspicious_unreadable(paths)
    suspicious_file(paths).write_text("{kaputt")
    assert suspicious_unreadable(paths)


def test_video_numbers_match_the_reference_run() -> None:
    """Wer den Referenzlauf ändert, muss auch das Erklärvideo ändern."""
    folder = resources.files("navigator.dashboard").joinpath("assets")
    shown = json.loads(folder.joinpath("erklaervideo_zahlen.json").read_text("utf-8"))
    whole = REFERENCE_PROFILES["gesamt"]
    for key, value in shown["groesster_rueckgang_seit_1973"].items():
        assert value == pytest.approx(-100 * whole[key]["Größter Verlust"], abs=0.051), key
    for key, value in shown["rendite_seit_2008"].items():
        assert value == pytest.approx(100 * REFERENCE_BACKTEST[key][0], abs=0.051), key
    for key, value in shown["rueckgang_seit_2008"].items():
        assert value == round(-100 * REFERENCE_BACKTEST[key][1]), key
    assert shown["zufallstest_seit_1973"] == round(100 * REFERENCE_P["zurueckhaltend"])
    base = 100 * REFERENCE_BACKTEST["Basis ohne Anpassung"][0]
    for key, value in shown["rendite_je_stufe"].items():
        assert value == pytest.approx(base + 100 * REFERENCE_GAP[key], abs=0.1), key
    report = Path(__file__).parents[1] / "docs" / "checkpoints" / "Empfehlung-2026-11-30.md"
    table = report.read_text(encoding="utf-8").split("## Zielgewichte")[1].split("\n## ")[0]
    rows = [line.split(" | ") for line in table.splitlines() if line.startswith("| ")]
    found = {r[0].removeprefix("| "): [r[2], r[1]] for r in rows}
    for name, (before, target) in shown["gewichte_30_11_2026"].items():
        assert [f"{before}".replace(".", ","), f"{target}".replace(".", ",")] == found[name], name
