"""Auftragsliste erst nach bewusster Wahl (E-166)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from navigator.paths import ProjectPaths
from navigator.settings import settings_file

APP = Path(__file__).parents[1] / "src" / "navigator" / "dashboard" / "app.py"


@pytest.fixture
def project(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> ProjectPaths:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    return ProjectPaths(root, demo=True)


def test_no_orders_before_the_choice(project: ProjectPaths) -> None:
    """Ohne bewusste Wahl oder mit unlesbaren Einstellungen gibt es keine Auftragsliste (E-166)."""
    project.portfolio.write_text("Klasse;Betrag\nAktien USA;70000\nGold;30000\n", "utf-8")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception
    assert any("Triff zuerst" in x.value for x in at.info)
    settings_file(project).write_text(
        '{"profil": "ausgeglichen", "aktienregionen": "markt", "makro_einfluss": "ohne"}'
    )
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not any("Triff zuerst" in x.value for x in at.info)
    settings_file(project).write_text("kaputt")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert any("neu festgelegt" in x.value for x in at.info)
