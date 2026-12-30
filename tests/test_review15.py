"""Befunde der fünfzehnten Prüfung (E-194 bis E-199)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from typer.testing import CliRunner

from navigator.allocation.chain import rebalance_core
from navigator.allocation.profile import PREMIUM_PLAIN, suggest_profile
from navigator.cli import app
from navigator.config import AppConfig, load_config
from navigator.dashboard.data import (
    choose_level,
    choose_profile,
    context_from_env,
    mandate_overview,
)
from navigator.data.own import save_upload
from navigator.mandates import create, delete, mandates, select, with_active
from navigator.paths import ProjectPaths
from navigator.settings import (
    Answers,
    read_answers,
    save_answers,
    save_level,
    save_profile,
    settings_file,
)

APP = Path(__file__).parents[1] / "src" / "navigator" / "dashboard" / "app.py"
CONFIG = Path(__file__).parents[1] / "config"


@pytest.fixture
def own() -> AppConfig:
    """Eigene Konfiguration: Diese Tests ändern sie."""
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


# ------------------------------------------------------------------ Vorschlag (E-194)
def test_suggestion_says_when_the_wish_is_not_careful(own: AppConfig) -> None:
    table = pd.DataFrame(
        {
            "Volatilität": [0.035, 0.057, 0.085, 0.118],
            "Größter Verlust": [-0.054, -0.10, -0.228, -0.379],
            "Vorsprung vor Geldmarkt": [0.019, 0.034, 0.040, 0.045],
            PREMIUM_PLAIN: [0.019, 0.031, 0.038, 0.043],
        },
        index=list(own.base.profiles),
    )
    for loss, wish, years, expected in (
        (0.15, 0.04, 8, "ausgeglichen"),
        (0.50, 0.05, 20, "offensiv"),
    ):
        out = suggest_profile(own, table, loss, wish, years, 0.019)
        assert out.profile == expected
        assert "nicht vorsichtig gerechnet" in out.conflict and " bis " in out.conflict
    careful = suggest_profile(own, table, 0.15, 0.03, 8, 0.019)
    assert careful.conflict == "" and "vorsichtiger Annahme erreicht" in careful.reasons[0]
    assert "liegt über dem" in suggest_profile(own, table, 0.15, 0.08, 8, 0.019).conflict


# ------------------------------------------------------------------ Antworten (E-195)
def test_answers_are_kept_and_checked(tmp_path: Path) -> None:
    paths = ProjectPaths(tmp_path)
    assert read_answers(paths) is None
    answers = Answers(20, 3.5, 12, "2026-12-30", "ausgeglichen")
    save_answers(paths, answers)
    assert read_answers(paths) == answers
    for broken in ({"rueckgang": "x"}, [], {"rueckgang": 20, "rendite": 4}, None):
        settings_file(paths).write_text(json.dumps({"profilfragen": broken}), encoding="utf-8")
        assert read_answers(paths) is None


def test_no_suggestion_before_the_questions_are_answered(project: ProjectPaths) -> None:
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not any("Vorschlag:" in x.value for x in [*at.success, *at.warning])
    at.select_slider(key="q_loss").set_value(20).run()
    at.button(key="q_show").click().run()
    assert not at.exception, at.exception
    assert any("Vorschlag:" in x.value for x in [*at.success, *at.warning])
    again = AppTest.from_file(str(APP), default_timeout=120).run()
    assert again.select_slider(key="q_loss").value == 20, "gespeichert"
    report = (project.reports / "monthly_latest.md").read_text(encoding="utf-8")
    assert "Rückgang bis 20 % tragbar" in report and "Vorschlag:" in report


# ------------------------------------------------------------------ Bericht zur Stufe (E-196)
def test_both_reports_name_the_same_level(project: ProjectPaths) -> None:
    ctx = context_from_env()
    choose_profile(ctx, "ausgeglichen", [], "kompakt")
    for level, label in (("ohne", "Ohne"), ("stark", "Stark"), ("zurueckhaltend", "Zurückh")):
        choose_level(ctx, level)
        for name in ("recommend_latest.md", "monthly_latest.md"):
            text = (project.reports / name).read_text(encoding="utf-8")
            assert f"**Makro-Einfluss:** {label}" in text, (level, name)


# ------------------------------------------------------------------ Mandate (E-197)
def test_one_run_updates_every_mandate(project: ProjectPaths) -> None:
    config = load_config(project.root / "config")
    create(project, "Stiftung")
    second = with_active(project)
    save_profile(config, second, "defensiv", [], "kompakt")
    save_level(config, second, "ohne")
    second.portfolio.write_text("Klasse;Betrag\nCash in Basiswährung;50000\n", encoding="utf-8")
    select(project, "")
    before = (second.reports / "snapshot" / "recommend.json").stat().st_mtime
    out = CliRunner().invoke(
        app, ["monthly", "--demo", "--root", str(project.root), "--simulations", "0"]
    )
    assert out.exit_code == 0, out.output
    assert "Weitere Mandate" in out.output and "Stiftung" in out.output
    assert (second.reports / "snapshot" / "recommend.json").stat().st_mtime > before
    text = (second.reports / "monthly_latest.md").read_text(encoding="utf-8")
    assert "**Mandat:** Stiftung" in text and "Defensiv" in text and "| kaufen |" in text
    table = mandate_overview(context_from_env()).set_index("Mandat")
    assert list(table.index) == ["Hauptdepot", "Stiftung"]
    assert "Defensiv" in table.loc["Stiftung", "Profil"]
    assert "Klassen anpassen" in table.loc["Stiftung", "Was ist zu tun?"]
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception, at.exception


def test_removed_mandate_keeps_its_files(tmp_path: Path) -> None:
    paths = ProjectPaths(tmp_path)
    create(paths, "Alt")
    now = with_active(paths)
    now.portfolio.write_text("x", encoding="utf-8")
    kept = delete(now)
    assert mandates(paths) == {"": "Hauptdepot"} and with_active(paths).mandate == ""
    assert (kept / now.portfolio.name).exists()


def test_cli_refuses_an_unknown_mandate(
    project: ProjectPaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NAVIGATOR_MANDATE", "m9")
    out = CliRunner().invoke(app, ["report", "--demo", "--root", str(project.root)])
    assert out.exit_code == 2
    assert not (project.root / "mandate" / "m9").exists()


# ------------------------------------------------------------------ Band (E-198)
def test_missing_class_is_bought_below_the_band() -> None:
    current = np.array([0.50, 0.50, 0.0, 0.0, 0.0])
    target = np.array([0.492, 0.49, 0.015, 0.003, 0.0])
    caps, cash = np.ones(5), np.array([False, False, False, False, True])
    new = rebalance_core(current, target, caps, 0.02, 0.2, cash)
    assert new[2] == pytest.approx(0.015), "fehlende Klasse ab 0,5 %"
    assert new[3] == 0.0, "winzige Ziele bleiben weg"
    assert new.sum() == pytest.approx(1.0)
    held = np.array([0.497, 0.493, 0.010, 0.0, 0.0])
    assert np.allclose(rebalance_core(held, target, caps, 0.02, 0.2, cash), held), "Band gilt"


# ------------------------------------------------------------------ Kleines (E-199)
def test_new_upload_names_lost_classes(own: AppConfig, tmp_path: Path) -> None:
    days = pd.date_range(end="2026-11-30", periods=70, freq="ME")
    both = "Datum;gold EUR;bitcoin EUR\n" + "\n".join(f"{d:%d.%m.%Y};100;200" for d in days)
    gold = "Datum;gold EUR\n" + "\n".join(f"{d:%d.%m.%Y};100" for d in days)
    _, notes = save_upload(own, tmp_path, "a.csv", both.encode())
    assert not any("entfallen" in n for n in notes)
    _, notes = save_upload(own, tmp_path, "b.csv", gold.encode())
    assert any("entfallen: bitcoin" in n for n in notes)
