"""Eigenes Portfolio einlesen und umschichten."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from navigator.allocation.chain import rebalance_core
from navigator.allocation.portfolio import (
    PortfolioError,
    portfolio_from_values,
    read_portfolio,
    trade_plan,
    write_portfolio,
)
from navigator.config import AppConfig

ASOF = pd.Timestamp("2026-11-30")


def _write(path: Path, text: str, encoding: str = "utf-8") -> Path:
    path.write_bytes(text.encode(encoding))
    return path


@pytest.mark.parametrize(
    ("text", "encoding"),
    [
        ("Klasse;Betrag\r\nAktien USA;60.000,00\r\nGold;40.000\r\n", "utf-8-sig"),
        ("asset,weight\nequity_us,0.6\ngold,0.4\n", "utf-8"),
        ("Kürzel;Gewicht %\ngold;40,0 %\nequity_us;60,0 %\n", "cp1252"),
        ("Klasse\tBetrag in EUR\nAktien USA\t60000.00\nGold\t40000.00\n", "utf-8"),
    ],
)
def test_reads_german_and_english_files(
    config: AppConfig, tmp_path: Path, text: str, encoding: str
) -> None:
    portfolio = read_portfolio(_write(tmp_path / "p.csv", text, encoding), config)
    assert portfolio.weights["equity_us"] == pytest.approx(0.6)
    assert portfolio.weights["gold"] == pytest.approx(0.4)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("Klasse;Betrag\nAktien Mars;5\n", "unbekannte Klasse"),
        ("Klasse;Betrag\nGold;viel\n", "keine Zahl"),
        ("Klasse;Betrag\nGold;-5\n", "negativer Wert"),
        ("Klasse;Betrag\nGold;0\n", "leer"),
        ("Klasse,Betrag\nGold,1000,50\n", "Semikolon"),
        ("foo;bar\nGold;5\n", "Spalten"),
        ("Klasse;Betrag\n", "mindestens eine Zeile"),
    ],
)
def test_bad_files_give_clear_messages(
    config: AppConfig, tmp_path: Path, text: str, message: str
) -> None:
    with pytest.raises(PortfolioError, match=message):
        read_portfolio(_write(tmp_path / "p.csv", text), config)


def test_write_and_read_roundtrip(config: AppConfig, tmp_path: Path) -> None:
    values = {"equity_us": 1234.56, "cash": 765.44}
    portfolio = read_portfolio(write_portfolio(tmp_path / "p.csv", values, config), config)
    assert portfolio.total == pytest.approx(2000.0)
    assert portfolio.weights["cash"] == pytest.approx(0.38272)


def test_band_ignores_small_and_closes_large_gaps() -> None:
    """Regression: Früher blieb die große Abweichung stehen und die kleine wurde gehandelt."""
    caps = np.ones(3)
    target = np.array([0.50, 0.30, 0.20])
    small = np.array([0.51, 0.295, 0.195])
    np.testing.assert_array_equal(rebalance_core(small, target, caps, 0.02, 0.0), small)
    large = np.array([0.60, 0.205, 0.195])
    new = rebalance_core(large, target, caps, 0.02, 0.0)
    assert new[0] == pytest.approx(0.50) and new[1] == pytest.approx(0.30)
    assert new.sum() == pytest.approx(1.0)


def test_rebalance_never_moves_away_from_target_and_keeps_turnover_limit() -> None:
    rng = np.random.default_rng(2)
    for _ in range(300):
        current, target = rng.dirichlet(np.ones(8)), rng.dirichlet(np.ones(8))
        new = rebalance_core(current, target, np.ones(8), 0.02, 0.2)
        assert new.sum() == pytest.approx(1.0) and (new >= -1e-12).all()
        assert (np.abs(target - new) <= np.abs(target - current) + 1e-12).all()
        assert np.clip(current - new, 0, None).sum() <= 0.2 + 1e-12


def test_trade_plan_amounts_and_action(config: AppConfig) -> None:
    target = pd.Series({"equity_us": 0.5, "gold": 0.5})
    plan = trade_plan(portfolio_from_values({"cash": 10_000.0}), target, config, ASOF)
    assert plan.needed and "Handlungsbedarf" in plan.message and "Verkäufe" not in plan.message
    assert plan.table.loc["gold", "Betrag"] == pytest.approx(5_000)  # Cash zählt nicht als Umschlag
    assert plan.table["Betrag"].sum() == pytest.approx(0.0)
    close = portfolio_from_values({"equity_us": 5_050.0, "gold": 4_950.0})
    calm = trade_plan(close, target, config, ASOF)
    assert not calm.needed and calm.message.startswith("Kein Handlungsbedarf")
    far = trade_plan(portfolio_from_values({"equity_us": 10_000.0}), target, config, ASOF)
    assert far.turnover == pytest.approx(0.2) and any("Umschlaggrenze" in n for n in far.notes)
