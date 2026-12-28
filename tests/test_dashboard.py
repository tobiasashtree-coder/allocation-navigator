"""Dashboard (M7): gleiche Zahlen wie die Kommandozeile, alle Reiter ohne Fehler."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from typer.testing import CliRunner

from navigator.cli import app
from navigator.dashboard.data import context_from_env, portfolio_frame, save_portfolio
from navigator.paths import ProjectPaths
from navigator.reporting.views import View, snapshot_path

APP = Path(__file__).resolve().parents[1] / "src" / "navigator" / "dashboard" / "app.py"
runner = CliRunner()


@pytest.fixture(scope="module")
def cli_outputs(demo_project: ProjectPaths) -> ProjectPaths:
    root = str(demo_project.root)
    for args in (
        ["regime", "run", "--method", "both", "--demo", "--root", root],
        ["debt", "run", "--demo", "--root", root, "--no-overlay"],
        ["recommend", "--demo", "--root", root, "--simulations", "5"],
    ):
        result = runner.invoke(app, args)
        assert result.exit_code == 0, result.output
    return demo_project


def test_view_roundtrip(tmp_path: Path) -> None:
    frame = pd.DataFrame({"x": [0.1234567890123, 2.0]}, index=pd.Index(["a", "b"], name="asset"))
    path = View("t", {"f": frame}, {"v": 1.5}).save(tmp_path / "s.json")
    loaded = View.load(path)
    assert loaded.values == {"v": 1.5}
    np.testing.assert_allclose(loaded.tables["f"]["x"], frame["x"], rtol=0, atol=1e-15)


def test_dashboard_shows_cli_numbers(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Abnahme M7: Zielgewichte im Dashboard = Zielgewichte der Kommandozeile (CSV)."""
    monkeypatch.setenv("NAVIGATOR_ROOT", str(cli_outputs.root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception, at.exception
    assert [t.label for t in at.tabs] == [
        "Übersicht",
        "Regime",
        "Schuldenzyklus",
        "Empfehlungen",
        "Backtest",
        "Daten und Qualität",
    ]
    shown = _overview(at)
    cli = _cli_targets(cli_outputs)
    assert set(shown.index) == set(cli.index)
    np.testing.assert_allclose(
        (shown["Ziel %"] / 100).to_numpy(), cli.loc[shown.index, "ab"].to_numpy(), atol=1e-12
    )
    assert abs(shown["Ziel %"].sum() - 100) < 1e-9
    snapshot = View.load(snapshot_path(cli_outputs.reports, "recommend"))
    assert snapshot.current and snapshot.values["main"] == "ab"
    for key, ok in snapshot.values["checks"]["ab"].items():
        assert ok, key
    assert any("DEMO-DATEN" in e.value for e in at.error)


def _overview(at: AppTest) -> pd.DataFrame:
    return next(t.value for t in at.table if "Ziel %" in t.value.columns)


def _cli_targets(paths: ProjectPaths) -> pd.DataFrame:
    frame = pd.read_csv(
        paths.reports / "recommend_targets.csv", sep=";", decimal=",", encoding="utf-8-sig"
    )
    return frame.set_index("Klasse")


def test_dashboard_other_variant_matches(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NAVIGATOR_ROOT", str(cli_outputs.root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    at.sidebar.selectbox[0].set_value("a").run()
    at.sidebar.toggle[0].set_value(True).run()
    assert not at.exception
    shown = _overview(at)
    cli = _cli_targets(cli_outputs)
    np.testing.assert_allclose(
        (shown["Ziel %"] / 100).to_numpy(), cli.loc[shown.index, "a+overlay"].to_numpy(), atol=1e-12
    )
    assert not at.sidebar.warning, "keine Szenario-Warnung ohne Änderung der Einstellungen"
    assert any("nicht die Hauptempfehlung" in i.value for i in at.info)


def test_dashboard_portfolio_and_outdated_snapshot(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    ctx = context_from_env()
    frame, error = portfolio_frame(ctx)
    assert error is None and frame["Betrag"].sum() == 0
    with pytest.raises(ValueError, match="leer"):
        save_portfolio(ctx, frame)
    frame.loc["cash", "Betrag"] = 50_000.0
    save_portfolio(ctx, frame)
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception, at.exception
    assert any(w.value.startswith("Handlungsbedarf") for w in at.warning)
    path = snapshot_path(ctx.paths.reports, "recommend")
    view = View.load(path)
    view.values.pop("chain_version")
    view.save(path)
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception, at.exception
    assert any("früheren Programmfassung" in w.value for w in at.warning)


def test_allocation_table_amounts() -> None:
    from navigator.reporting.views import allocation_table

    detail = pd.DataFrame(
        {
            "Klasse": ["A", "B"],
            "Ampel": ["grün", "rot"],
            "Ziel": [0.25, 0.75],
            "Basis": [0.5, 0.5],
            "Begründung": ["", ""],
        },
        index=pd.Index(["a", "b"], name="asset"),
    )
    table = allocation_table(View("recommend", {"detail:x": detail}, {}), "x", 10_000)
    assert list(table.index) == ["b", "a"]
    assert table.loc["b", "Betrag"] == pytest.approx(7_500)
    assert table.loc["a", "Abweichung Pp."] == pytest.approx(-25)
