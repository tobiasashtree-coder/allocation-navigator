"""Befunde der neunzehnten unabhängigen Prüfung (E-218 bis E-221)."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from navigator.allocation.base import WORLD
from navigator.allocation.portfolio import RESERVE, Portfolio, read_portfolio, trade_plan
from navigator.allocation.recommend import RecommendInputs, inputs_folder
from navigator.config import AppConfig, load_config
from navigator.dashboard.data import (
    context_from_env,
    delete_private_files,
    private_files,
    save_positions,
    write_values,
)
from navigator.data.own import FOLDER, template
from navigator.data.pipeline import make_cache, make_providers
from navigator.data.universe import SeriesLoader, UniverseBuilder
from navigator.monthly import run_monthly
from navigator.orders import orders_blocked
from navigator.paths import ProjectPaths
from navigator.positions import (
    Position,
    PositionsError,
    follow,
    from_table,
    own_funds,
    read_depot,
    read_positions,
    table,
    totals,
    write_positions,
)
from navigator.settings import apply_settings, save_commercial, without_private_sources

CONFIG = Path(__file__).parents[1] / "config"
APP = Path(__file__).parents[1] / "src" / "navigator" / "dashboard" / "app.py"
ASOF = pd.Timestamp("2026-10-31")
NOVEMBER = pd.Timestamp("2026-11-30")


@pytest.fixture
def own() -> AppConfig:
    return load_config(CONFIG)


@pytest.fixture
def project(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> ProjectPaths:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    return ProjectPaths(root, demo=True)


# ------------------------------------------------------------- Gewerbliche Nutzung (E-218)
def test_stored_private_prices_are_not_read(project: ProjectPaths) -> None:
    ctx = context_from_env()
    private = make_cache(ctx.config, ctx.paths)
    assert not private.blocked and private.read("yfinance", "GLD") is not None
    config = without_private_sources(ctx.config)
    cache = make_cache(config, ctx.paths)
    assert {"yfinance", "tiingo", "coinmetrics"} <= cache.blocked
    assert cache.read("yfinance", "GLD") is None and cache.read("yfinance#2", "GLD") is None
    assert cache.is_blocked("static", "jst:gdp@USA") and cache.is_blocked("static", "aqr_tsmom:x")
    assert not cache.is_blocked("static", "french_us_factors:x") and not cache.is_blocked(
        "fred", "x"
    )
    loader = SeriesLoader(cache, make_providers(config, ctx.paths))
    returns = UniverseBuilder(config, loader).build("EUR", ASOF).returns
    for asset in ("gold", "bitcoin", "trend"):
        assert asset not in returns or returns[asset].dropna().empty or asset == "gold"
    assert not {"yfinance", "tiingo", "coinmetrics"} & set(loader.used.values())


def test_switch_blocks_the_old_result_and_offers_deletion(project: ProjectPaths) -> None:
    ctx = context_from_env()
    checks = {"x": True}
    save_commercial(ctx.paths, True)
    ctx = context_from_env()
    assert "private Nutzung" in orders_blocked(ctx.config, ctx.paths, checks, need_choice=False)
    files = private_files(ctx)
    assert files and all("fred" not in str(p) for p in files if p.is_file())
    assert delete_private_files(ctx) == len(files) and not private_files(ctx)
    assert list((ctx.paths.raw / "fred").glob("*.parquet")), "öffentliche Daten bleiben"


def test_run_after_the_switch_uses_only_own_prices(project: ProjectPaths) -> None:
    """Privater Zwischenspeicher vorhanden, dann umgeschaltet: Kein privater Kurs rechnet mit."""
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
    assert list((project.raw / "yfinance").glob("*.parquet"))
    run = run_monthly(config, project, NOVEMBER, 5)
    assert run.succeeded("Empfehlung"), [(s.name, s.message) for s in run.steps]
    inputs = RecommendInputs.load(inputs_folder(project))
    assert inputs is not None and not inputs.private
    for asset in ("bitcoin", "trend"):  # ohne öffentliche Ersatzreihe
        assert inputs.returns[asset].first_valid_index() > pd.Timestamp("2021-01-01"), asset


# --------------------------------------------------------------- Einzelne Fonds (E-219)
DEPOT = """Depot 123;Stand 30.12.2026;;;
;;;;
Stück;Bezeichnung;ISIN;Kurswert in EUR;Währung
10;Mein Weltfonds;IE00B3YLTY66;10.000,00;EUR
5;"Mischfonds; ausgewogen";DE0008475005;4.000,50;EUR
3;US-Fonds;US4642872000;1.000,00;USD
;Gesamt;;15.000,50;EUR
"""


def test_depot_file_is_read_and_remembers_the_classes(own: AppConfig) -> None:
    known = [
        Position("Misch", "DE0008475005", "equity_us", 300.0),
        Position("Misch", "DE0008475005", "bond_eur_long", 100.0),
    ]
    rows, notes = read_depot("depot.csv", DEPOT.encode("cp1252"), known, own)
    assert [(p.isin, p.asset, p.value) for p in rows] == [
        ("IE00B3YLTY66", WORLD, 10_000.0),
        ("DE0008475005", "equity_us", 3_000.38),
        ("DE0008475005", "bond_eur_long", 1_000.12),
        ("US4642872000", "", 1_000.0),
    ]
    assert len(notes) == 1 and "USD" in notes[0]
    for bad in (b"", b"a;b;c\n1;2;3\n", b"\xff\xfe\x00"):
        with pytest.raises(PositionsError):
            read_depot("x.csv", bad, [], own)
    with pytest.raises(PositionsError, match="nicht lesbar"):
        read_depot("x.xlsx", b"kein Excel", [], own)


def test_positions_file_round_trip(own: AppConfig, tmp_path: Path) -> None:
    path = tmp_path / "positionen.csv"
    rows = [
        Position("=Böse;Formel", "", "gold", 12.5),
        Position("Tagesgeld", "", RESERVE, 100.0),
    ]
    write_positions(path, rows, own)
    back = read_positions(path, own)
    assert back[0].name == "Böse Formel" and back[1].asset == RESERVE
    assert from_table(table(back, own), own) == back
    path.write_text("kaputt", "utf-8")
    with pytest.raises(PositionsError, match="beschädigt"):
        read_positions(path, own)


@pytest.mark.parametrize(
    ("row", "text"),
    [
        ({"Name": "A", "Klasse": "Gold", "Wert": "viel"}, "keine Zahl"),
        ({"Name": "A", "Klasse": None, "Wert": "5"}, "Klasse wählen"),
        ({"Name": "A", "ISIN": "DE1", "Klasse": "Gold", "Wert": "5"}, "keine ISIN"),
        ({"Name": "A", "Klasse": "Gold", "Wert": "-5"}, "gültiger Betrag"),
    ],
)
def test_wrong_entries_are_explained(own: AppConfig, row: dict[str, str], text: str) -> None:
    with pytest.raises(PositionsError, match=text):
        from_table(pd.DataFrame([row]), own)


@pytest.mark.parametrize("split", ["risiko", "kompakt"])
def test_positions_follow_executed_orders(own: AppConfig, split: str) -> None:
    """Nach beliebigen Aufträgen passen die Positionen wieder zur Summe je Klasse."""
    own.base.equity_split = split  # type: ignore[assignment]
    rng = np.random.default_rng(19)
    target = pd.Series({"equity_us": 0.3, "gold": 0.3, "bond_eur_long": 0.4})
    rows = [
        Position("A", "", "equity_us", 30_000.0),
        Position("B", "", "equity_us", 10_000.0),
        Position("C", "", "commodities", 40_000.0),
        Position("Geld", "", "cash", 20_000.0),
    ]
    for _ in range(20):
        rows = [
            Position(p.name, p.isin, p.asset, round(p.value * rng.uniform(0.6, 1.4), 2))
            for p in rows
        ]
        sums = pd.Series(totals(rows))
        total = float(sums.sum())
        plan = trade_plan(Portfolio(sums / total, total), target, own, ASOF)
        values = {str(k): float(v) * total for k, v in plan.table["Neu"].items()}
        rows = follow(rows, values, own)
        assert sum(p.value for p in rows) == pytest.approx(total, abs=0.1)
        kept = [p for p in rows if p.name in "AB" and p.value > 0]
        if len(kept) == 2:
            assert own_funds(rows, own)[WORLD if split == "kompakt" else "equity_us"].endswith(
                "1 weitere"
            )


def test_saved_positions_feed_portfolio_and_orders(project: ProjectPaths) -> None:
    ctx = context_from_env()
    rows = [
        Position("Fonds Eins", "LU0290358497", "gold", 30_000.0),
        Position("Fonds Zwei", "", "gold", 20_000.0),
        Position("Reserve", "", RESERVE, 5_000.0),
    ]
    save_positions(ctx, rows)
    held = read_portfolio(ctx.paths.portfolio, ctx.config)
    assert held.total == 50_000 and held.reserve == 5_000
    write_values(ctx, pd.Series({"gold": 25_000.0, "equity_us": 25_000.0}), 5_000.0)
    after = {p.name: p.value for p in read_positions(ctx.paths.positions, ctx.config)}
    assert after["Fonds Eins"] == 15_000 and after["Aktien USA"] == 25_000
    page = AppTest.from_file(str(APP), default_timeout=60).run()
    assert not page.exception


# ------------------------------------------------------------------------- Meldungen (E-220)
def test_message_counts_funds_and_names_the_rest(own: AppConfig) -> None:
    target = pd.Series({"equity_us": 0.5, "gold": 0.5})
    plan = trade_plan(Portfolio(pd.Series({"cash": 1.0}), 1_000.0), target, own, ASOF)
    assert "2 Klassen anpassen, dazu Cash abbauen" in plan.message
