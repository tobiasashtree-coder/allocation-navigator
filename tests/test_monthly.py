"""Monatsbetrieb (M8): ein vollständiger Lauf ohne Eingriffe."""

from __future__ import annotations

import shutil
from pathlib import Path

import pandas as pd
from typer.testing import CliRunner

from navigator.allocation.portfolio import write_portfolio
from navigator.cli import app
from navigator.config import load_config
from navigator.data.pipeline import FetchResult
from navigator.monthly import (
    MonthlyRun,
    Step,
    data_notes,
    previous_snapshot,
    series_name,
    write_monthly_report,
)
from navigator.paths import ProjectPaths
from navigator.reporting.views import latest_debt
from navigator.settings import save_level, save_profile

runner = CliRunner()


def test_monthly_runs_end_to_end(demo_project: ProjectPaths, tmp_path: Path) -> None:
    """Abnahme M8: ``navigator monthly`` läuft ohne Eingriffe durch und schreibt den Bericht."""
    root = tmp_path / "project"
    shutil.copytree(demo_project.root, root)
    result = runner.invoke(
        app,
        ["monthly", "--demo", "--root", str(root), "--simulations", "5", "--asof", "2026-09-30"],
    )
    assert result.exit_code == 0, result.output
    for step in (
        "Datenabruf",
        "Validierung",
        "Regime",
        "Schuldenzyklus",
        "Empfehlung",
        "Monatsbericht",
    ):
        assert step in result.output
    reports = root / "reports_demo"
    text = (reports / "monthly_latest.md").read_text(encoding="utf-8")
    assert "Empfohlene Gewichtung zum Stichtag 30.09.2026" in text
    assert "DEMO-DATEN" in text
    assert (reports / "monthly_latest.html").exists()
    assert (reports / "monthly" / "2026-09-30.md").exists()
    assert (reports / "snapshot" / "archive" / "recommend_2026-09-30.json").exists()
    # zweiter Monat: Vergleich mit dem Vormonat erscheint
    second = runner.invoke(
        app,
        ["monthly", "--demo", "--root", str(root), "--simulations", "5", "--asof", "31.10.2026"],
    )
    assert second.exit_code == 0, second.output
    text = (reports / "monthly_latest.md").read_text(encoding="utf-8")
    assert "Vormonat %" in text
    assert previous_snapshot(reports, "2026-10-31") is not None
    again = runner.invoke(app, ["report", "--demo", "--root", str(root)])
    assert again.exit_code == 0, again.output
    _check_stale_and_portfolio(root, reports)


def _check_stale_and_portfolio(root: Path, reports: Path) -> None:
    """Gescheiterte Empfehlung: deutlich „VERALTET“, Archiv bleibt; Portfolio ergibt Aktionen."""
    config = load_config(root / "config")
    paths = ProjectPaths(root=root, demo=True)
    archive = reports / "monthly" / "2026-10-31.md"
    before = archive.read_text(encoding="utf-8")
    failed = MonthlyRun()
    failed.steps.append(Step("Empfehlung", "Fehler", 0.0, "kaputt"))
    write_portfolio(paths.portfolio, {"cash": 1000.0}, config)
    save_profile(config, paths, config.base.profile, [], config.base.equity_split)
    save_level(config, paths, "zurueckhaltend")
    text = write_monthly_report(config, paths, failed).read_text(encoding="utf-8")
    assert "VERALTET" in text and "Handlungsbedarf" in text
    assert archive.read_text(encoding="utf-8") == before
    paths.portfolio.write_text("Klasse;Betrag\nAktien Mars;5\n", encoding="utf-8")
    text = write_monthly_report(config, paths, None).read_text(encoding="utf-8")
    assert "Portfolio nicht lesbar" in text and "Aktien Mars" in text


def test_failed_step_is_reported_and_dependents_skipped() -> None:
    run = MonthlyRun()

    def boom() -> str:
        raise ValueError("kaputt")

    run.run("Regime", boom)
    run.run("Empfehlung", lambda: "ok", needs=["Regime"])
    run.run("Bericht", lambda: "ok")
    status = {s.name: s.status for s in run.steps}
    assert status == {"Regime": "Fehler", "Empfehlung": "übersprungen", "Bericht": "ok"}
    assert "kaputt" in run.steps[0].message
    assert not run.ok
    assert pd.notna(run.steps[0].seconds)


def test_missing_and_stale_series_are_named() -> None:
    failed = [FetchResult("debt.US.x", "macro", "fehlgeschlagen", message="imf: HTTP 403")]
    stale = [FetchResult("indicator.y", "macro", "veraltet", last_obs="2026-09-30")]
    text = data_notes(failed, stale)
    assert "IMF 1" in text and "indicator.y (bis 2026-09-30)" in text
    config = load_config(Path(__file__).parents[1] / "config")
    assert series_name("asset.bond_eur_short.synth_bund_2y.yield", config).startswith("EUR-Staats")
    assert series_name("debt.US.dsr", config) == "Schuldendaten USA"


def test_latest_debt_never_shows_old_values() -> None:
    """Regression: ``groupby().last()`` zeigte bei fehlenden Daten Jahre alte Werte."""
    history = pd.DataFrame(
        {
            "date": pd.to_datetime(["2020-12-31", "2026-11-30"] * 2),
            "country": ["DE", "DE", "US", "US"],
            "score": [55.0, None, 40.0, 45.0],
        }
    )
    last = latest_debt(history)
    assert pd.isna(last.loc["DE", "score"]) and last.loc["US", "score"] == 45.0
