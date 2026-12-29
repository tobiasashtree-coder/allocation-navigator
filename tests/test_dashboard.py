"""Dashboard (M7): gleiche Zahlen wie die Kommandozeile, alle Reiter ohne Fehler."""

from __future__ import annotations

import re
import shutil
from html import unescape
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from typer.testing import CliRunner

from navigator.cli import app
from navigator.config import AppConfig
from navigator.dashboard.data import (
    choose_level,
    context_from_env,
    portfolio_frame,
    save_portfolio,
)
from navigator.paths import ProjectPaths
from navigator.reporting.views import View, derivation, snapshot_path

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
    assert at.sidebar.radio[0].options == [
        "Übersicht",
        "Mein Profil",
        "Umfeld",
        "Wie die Gewichte entstehen",
        "Schuldenzyklus",
        "Backtest",
        "Daten",
        "So funktioniert es",
    ]
    shown = _overview(at)
    cli = _cli_targets(cli_outputs)
    assert set(shown.index) == set(cli.index)
    np.testing.assert_allclose(shown, cli.loc[shown.index, "ab"] * 100, atol=0.0501)
    snapshot = View.load(snapshot_path(cli_outputs.reports, "recommend"))
    assert snapshot.current and snapshot.values["main"] == "ab"
    for key, ok in snapshot.values["checks"]["ab"].items():
        assert ok, key
    assert any("DEMO-DATEN" in e.value for e in at.error)


def _overview(at: AppTest) -> pd.Series:
    """Zielgewichte in %, wie sie in der Übersicht stehen (eine Nachkommastelle)."""
    pages = [e.proto.body for e in at.get("html")]
    page = next(p for p in pages if "data-asset" in p)
    found = re.findall(r'nv-name">([^<]+)<.*?nv-target">([\d,]+) %', page)
    return pd.Series({unescape(k): float(v.replace(",", ".")) for k, v in found})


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
    np.testing.assert_allclose(shown, cli.loc[shown.index, "a+overlay"] * 100, atol=0.0501)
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


def test_every_page_renders(cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NAVIGATOR_ROOT", str(cli_outputs.root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    for page in at.sidebar.radio[0].options:
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, (page, at.exception)


def test_macro_level_is_applied_and_remembered(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Die gewählte Stufe gilt in Übersicht und Monatsbericht und bleibt gespeichert."""
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    choose_level(context_from_env(), "stark")
    ctx = context_from_env()
    assert ctx.config.base.outputs["main_variant"] == "ab@stark"
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception, at.exception
    cli = _cli_targets(cli_outputs)
    shown = _overview(at)
    np.testing.assert_allclose(shown, cli.loc[shown.index, "ab@stark"] * 100, atol=0.0501)
    report = ctx.markdown("monthly_latest.md")
    assert report and "Makro-Einfluss stark" in report
    view = View.load(snapshot_path(ctx.paths.reports, "recommend"))
    top = float(view.tables["level_probs"]["ab@stark"].max()) * 100
    assert f"| {top:.0f} |" in report, "Tabelle und Text nutzen dieselben Wahrscheinlichkeiten"


def test_derivation_repeats_the_calculation(cli_outputs: ProjectPaths, config: AppConfig) -> None:
    """Der gezeigte Rechenweg führt zu denselben Zahlen wie die Empfehlung."""
    view = View.load(snapshot_path(cli_outputs.reports, "recommend"))
    for variant in ("ab", "ab@ausgewogen", "ab@stark", "b"):
        rows = [derivation(view, config, variant, str(a)) for a in view.tables["targets"].index]
        for d in rows:
            assert d.target == pytest.approx(d.base + d.overlay + d.tilt, abs=1e-9)
            assert d.tilt == 0 or np.sign(d.tilt) == np.sign(d.raw)
        # Eine Seite wird nur durch den Tracking Error gekürzt, die andere durch den Ausgleich
        assert sum(d.tilt for d in rows) == pytest.approx(0.0, abs=1e-9)


def test_quadrant_map_position() -> None:
    from navigator.allocation.chain import QUADRANT_LABELS
    from navigator.dashboard.ui import map_position, quadrant_map

    names = list(QUADRANT_LABELS.values())
    neutral = pd.Series(0.25, index=names)
    assert map_position(neutral) == pytest.approx((0.5, 0.5))
    sure = pd.Series([1.0 if n == "Stagflation" else 0.0 for n in names], index=names)
    assert map_position(sure) == (0.0, 1.0)
    html = quadrant_map({"a": neutral, "b": sure}, {"a": "<A>", "b": "B"})
    assert "&lt;A&gt;" in html and "<A>" not in html


def test_html_is_escaped() -> None:
    from navigator.dashboard.ui import weights_table

    evil = "<script>x</script>"
    row = {"Klasse": evil, "Ziel %": 1.0, "Basis %": 1.0, "Abweichung Pp.": 0.0}
    table = pd.DataFrame([{**row, "Ampel": evil, "Begründung": evil}], index=["a"])
    assert "<script>" not in weights_table(table, {"a": evil}, evil)


def test_amounts_in_german_and_english_notation() -> None:
    """„50.000“ sind fünfzigtausend, nicht fünfzig (Review vom 29.12.2026)."""
    from navigator.dashboard.data import parse_amounts

    texts = ["1.000.000", "250.000", "1.250.000,50", "50,5", "1,250,000", "12.5", "", None, "7 €"]
    want = [1e6, 250_000, 1_250_000.5, 50.5, 1_250_000, 12.5, 0, 0, 7]
    assert list(parse_amounts(pd.Series(texts))) == want
    for bad in ("abc", "-5", "nan", "inf", "1.2.3"):
        with pytest.raises(ValueError, match=re.escape(bad)):
            parse_amounts(pd.Series([bad]))


def test_amount_field_reads_thousands(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NAVIGATOR_ROOT", str(cli_outputs.root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    at.text_input[0].set_value("250.000").run()
    assert not at.exception
    assert any("250.000,00 EUR" in c.value for c in at.caption)


def test_situation_names_the_real_cause() -> None:
    """Klein, weil A keine Richtung zeigt, oder klein, weil A und B uneins sind."""
    from navigator.allocation.chain import clear_view, situation_text
    from navigator.config import QUADRANTS

    b = pd.Series([0.0, 0.1, 0.9, 0.0], index=list(QUADRANTS))
    neutral = pd.Series([0.21, 0.25, 0.24, 0.30], index=list(QUADRANTS))
    sure = pd.Series([0.05, 0.10, 0.10, 0.75], index=list(QUADRANTS))
    assert not clear_view(neutral) and clear_view(sure)
    text = situation_text(neutral, b, 0.34)
    assert "Ohne klare Richtung" in text and "deshalb bleibt" not in text
    assert "deshalb bleibt" in situation_text(sure, b, 0.2)


def test_profile_change_is_computed_and_shown(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Profilwechsel rechnet aus den gespeicherten Eingaben; alle Ausgaben passen dazu."""
    from navigator.allocation.recommend import RecommendInputs, inputs_folder, load_and_recommend
    from navigator.dashboard.data import choose_profile, needs_recompute

    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    ctx = context_from_env()
    assert RecommendInputs.load(inputs_folder(ctx.paths)) is not None
    choose_profile(ctx, "wachstum", ["bitcoin"])
    view = ctx.view("recommend")
    assert view is not None and not needs_recompute(ctx, view)
    weights = view.tables["targets"]["ab"]
    assert "bitcoin" not in weights.index and weights.sum() == pytest.approx(1.0)
    full = load_and_recommend(ctx.config, ctx.paths, pd.Timestamp(view.values["asof"]))
    np.testing.assert_allclose(
        weights.to_numpy(), full.variants["ab"].target.weights[weights.index].to_numpy(), atol=1e-9
    )
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception, at.exception
    shown = _overview(at)
    assert shown.sum() == pytest.approx(100.0, abs=1.0)
    assert any("Profil Wachstum ohne Bitcoin" in e.proto.body for e in at.get("html"))


def test_errors_are_explained_in_german(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    monkeypatch.setenv("NAVIGATOR_FRIENDLY_ERRORS", "1")
    path = snapshot_path(context_from_env().paths.reports, "recommend")
    path.write_text("{kaputt", encoding="utf-8")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception
    assert any("konnte nicht gezeigt werden" in e.value for e in at.error)
