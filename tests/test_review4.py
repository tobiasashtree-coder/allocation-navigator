"""Regressionstests zu den Befunden der vierten Prüfung (E-136 bis E-139)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import requests
from streamlit.testing.v1 import AppTest

from navigator import jobs
from navigator.allocation.chain import rebalance_core
from navigator.allocation.portfolio import portfolio_from_values, trade_plan
from navigator.allocation.profile import suggest_profile
from navigator.config import AppConfig
from navigator.dashboard.data import choose_profile, context_from_env, needs_recompute
from navigator.data.pipeline import NoConnectionError, make_providers, update_data
from navigator.data.providers.base import ProviderError
from navigator.monthly import MonthlyRun
from navigator.paths import ProjectPaths
from navigator.regimes.hmm import overlap_weight
from navigator.reporting.views import (
    CHAIN_VERSION,
    View,
    evidence_text,
    load_view,
    profile_statistics_table,
    snapshot_path,
    tested_with,
)
from navigator.settings import apply_settings, implementation_chosen, save_profile, with_choice
from navigator.setup_app import SetupError, test_fred_key

ROOT = Path(__file__).parents[1]
APP = ROOT / "src" / "navigator" / "dashboard" / "app.py"
tested_with.__test__ = False  # type: ignore[attr-defined]


# --------------------------------------------------------------------- Freies Geld (E-136)
def test_free_cash_is_invested_at_once() -> None:
    """60 % Aktien und 40 % Cash: Das Geld ist sofort verteilt, nur Verkäufe sind begrenzt."""
    current = np.array([0.60, 0.0, 0.0, 0.40])
    target = np.array([0.20, 0.50, 0.30, 0.0])
    is_cash = np.array([False, False, False, True])
    new = rebalance_core(current, target, np.ones(4), 0.02, 0.20, is_cash)
    assert new[3] == pytest.approx(0.0)
    assert new[0] == pytest.approx(0.40), "Verkauft werden höchstens 20 %"
    assert new.sum() == pytest.approx(1.0)


def test_rebalance_with_cash_keeps_all_promises() -> None:
    rng = np.random.default_rng(5)
    is_cash = np.arange(8) == 7
    for _ in range(300):
        current, target = rng.dirichlet(np.ones(8)), rng.dirichlet(np.ones(8))
        new = rebalance_core(current, target, np.ones(8), 0.02, 0.2, is_cash)
        assert new.sum() == pytest.approx(1.0) and (new >= -1e-12).all()
        assert (np.abs(target - new) <= np.abs(target - current) + 1e-12).all()
        assert np.clip(current - new, 0, None)[~is_cash].sum() <= 0.2 + 1e-12
        if current[7] > target[7] + 0.02:
            assert new[7] == pytest.approx(target[7]), "freies Geld bleibt nicht liegen"


def test_trade_plan_invests_cash_completely(config: AppConfig) -> None:
    target = pd.Series({"equity_us": 0.2, "gold": 0.4, "bond_us_long": 0.4})
    portfolio = portfolio_from_values({"equity_us": 60_000.0, "cash": 40_000.0})
    plan = trade_plan(portfolio, target, config, pd.Timestamp("2026-11-30"))
    assert plan.table.loc["cash", "Neu"] == pytest.approx(0.0)
    assert plan.table["Betrag"].sum() == pytest.approx(0.0, abs=1e-6)


# --------------------------------------------------------------------- Methode B (E-137)
def test_overlap_weight_matches_variance_of_overlapping_windows() -> None:
    """Mittel gleitender 6-Monats-Veränderungen: Varianz sechsmal so groß wie bei unabhängigen."""
    rng = np.random.default_rng(1)
    noise = rng.normal(size=(4000, 245))
    windows = np.stack([noise[:, i : i + 6].sum(axis=1) for i in range(240)], axis=1)
    inflation = windows.mean(axis=1).var() / (windows.var() / 240)
    assert 1 / inflation == pytest.approx(overlap_weight(6), rel=0.1)
    assert overlap_weight(1) == 1.0


# --------------------------------------------------------------------- Rückschau (E-138)
def test_backtest_hint_names_selection_and_bitcoin(config: AppConfig) -> None:
    assert tested_with(None, config) == ""
    text = tested_with(None, with_choice(config, "ausgeglichen", ["bitcoin"], "risiko"))
    assert "Ohne Bitcoin" in text and "zu hoch" in text
    other = tested_with(None, with_choice(config, "ausgeglichen", [], "einfach"))
    assert "berücksichtigen deine Auswahl nicht" in other and "Bitcoin" not in other


def test_base_only_text_follows_the_numbers(config: AppConfig) -> None:
    returns = pd.DataFrame({"Rendite p. a.": [0.05, 0.06]})
    from navigator.backtest.run import BASE, MAIN

    returns.index = pd.Index([BASE, MAIN])
    view = View(
        "backtest", {"metrics_test": returns}, {"chain_version": CHAIN_VERSION, "level_p": {}}
    )
    view.values["placebo_p"] = 0.5
    assert "weniger" in evidence_text(view, config, "ohne")
    returns.iloc[:, 0] = [0.06, 0.05]
    assert "mehr" in evidence_text(view, config, "ohne")


def test_suggestion_without_money_market_rate(config: AppConfig) -> None:
    table = profile_statistics_table(None)
    out = suggest_profile(config, table, 0.60, 0.10, 20, float("nan"))
    assert out.profile is not None and not out.conflict
    assert any("nach dem ersten Datenlauf" in r for r in out.reasons)


# --------------------------------------------------------------------- Währung und Umsetzung
def test_currency_is_saved_and_used(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """CHF gilt nach der Wahl dauerhaft; Bericht und Übersicht rechnen damit."""
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    choose_profile(context_from_env(), "ausgeglichen", [], "risiko", "CHF")
    ctx = context_from_env()
    assert ctx.config.currency.base == "CHF"
    rec = ctx.view("recommend")
    assert rec is not None and rec.values["base_currency"] == "CHF"
    assert not needs_recompute(ctx, rec)
    choose_profile(ctx, "ausgeglichen", ["bitcoin"], "risiko")  # rechnet weiter in CHF
    again = context_from_env().view("recommend")
    assert again is not None and again.values["base_currency"] == "CHF"
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception, at.exception


def test_unknown_currency_is_ignored(config: AppConfig, tmp_path: Path) -> None:
    paths = ProjectPaths(tmp_path)
    save_profile(config, paths, "ausgeglichen", [], "risiko", "USD")
    assert apply_settings(config, paths).currency.base == "USD"
    with pytest.raises(ValueError, match="unbekannte Währung"):
        save_profile(config, paths, "ausgeglichen", [], "risiko", "XYZ")


def test_overview_asks_once_how_to_implement(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    assert not implementation_chosen(context_from_env().paths)
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert at.radio(key="first_split").value is None, "keine stille Vorauswahl"
    assert next(b for b in at.button if b.label == "So einrichten").disabled
    at.radio(key="first_profile").set_value("ausgeglichen").run()
    at.radio(key="first_split").set_value("einfach").run()
    at.radio(key="first_level").set_value("ohne").run()
    next(b for b in at.button if b.label == "So einrichten").click().run()
    assert not at.exception, at.exception
    ctx = context_from_env()
    assert ctx.config.base.equity_split == "einfach" and implementation_chosen(ctx.paths)
    assert ctx.config.base.outputs["main_variant"] == "ohne"
    assert all(b.label != "So einrichten" for b in at.button)


# --------------------------------------------------------------------- Datenlauf (E-139)
def test_broken_snapshot_counts_as_missing(tmp_path: Path) -> None:
    path = tmp_path / "recommend.json"
    assert load_view(path) is None
    View("recommend", {}, {"a": 1}).save(path)
    loaded = load_view(path)
    assert loaded is not None and loaded.values == {"a": 1}
    assert not list(tmp_path.glob("*.tmp"))
    path.write_text(path.read_text()[:20])
    assert load_view(path) is None


def test_dashboard_survives_broken_snapshot(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    snapshot_path(context_from_env().paths.reports, "recommend").write_text("{kaputt")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception and not at.error[1:], "nur der Demo-Hinweis"
    assert any("Neue Daten laden" in b.label for b in at.sidebar.button)


def test_no_connection_stops_early(config: AppConfig, tmp_path: Path) -> None:
    """Ohne Internet endet der Lauf nach wenigen Versuchen mit einer klaren Meldung."""
    shutil.copytree(ROOT / "config", tmp_path / "config")
    paths = ProjectPaths(tmp_path, demo=True)
    providers = make_providers(config, paths)
    calls: list[int] = []

    def offline(request: object) -> pd.DataFrame:
        calls.append(1)
        raise ProviderError("Abruf gescheitert für https://…: keine Verbindung")

    for provider in providers.values():
        provider.fetch_series = offline  # type: ignore[method-assign]
    with pytest.raises(NoConnectionError, match="Internetverbindung"):
        update_data(config, paths, providers, snapshot=False)
    assert len(calls) < 40


def test_job_can_be_cancelled(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    job = jobs.Job("monthly", process, tmp_path / "x.log")
    monkeypatch.setattr(jobs, "_current", job)
    jobs.stop()
    process.wait(timeout=10)
    assert job.cancelled and not job.running and not job.ok


@pytest.mark.parametrize(
    ("status", "text", "accepted"),
    [(200, "{}", True), (400, "The value for variable api_key is not registered.", False)],
)
def test_fred_key_is_tried(
    monkeypatch: pytest.MonkeyPatch, status: int, text: str, accepted: bool
) -> None:
    class Reply:
        status_code = status

    Reply.text = text  # type: ignore[attr-defined]
    monkeypatch.setattr(requests, "get", lambda *a, **k: Reply())
    secret = "a" * 32
    if accepted:
        assert test_fred_key(secret)
    else:
        with pytest.raises(SetupError) as caught:
            test_fred_key(secret)
        assert secret not in str(caught.value)


def test_fred_key_is_accepted_without_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise requests.ConnectionError("kein Netz")

    monkeypatch.setattr(requests, "get", fail)
    assert not test_fred_key("a" * 32), "gespeichert, aber als ungeprüft gemeldet"


def test_offline_message_is_plain(config: AppConfig, tmp_path: Path) -> None:
    """Der gescheiterte Schritt nennt die Meldung ohne technischen Namen."""

    def offline() -> str:
        raise NoConnectionError("Keine Verbindung zu den Datenquellen.")

    run = MonthlyRun()
    assert not run.run("Datenabruf", offline)
    assert run.steps[0].message == "Keine Verbindung zu den Datenquellen."
