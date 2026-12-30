"""Anwendung ohne Terminal: Einrichtung, Schlüssel, Übernahme, Hintergrundläufe."""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from navigator import jobs
from navigator.dashboard.control import allowed_request
from navigator.desktop import dashboard_flags, free_port, job_running
from navigator.http import HttpClient, HttpError
from navigator.monthly import STEPS, MonthlyRun
from navigator.paths import ProjectPaths
from navigator.setup_app import (
    SetupError,
    import_project,
    prepare_home,
    read_keys,
    save_keys,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
APP = REPO_ROOT / "src" / "navigator" / "dashboard" / "app.py"
FAKE_FRED = "0123456789abcdef" * 2
FAKE_TIINGO = "f" * 40


@pytest.fixture()
def bundle(tmp_path: Path) -> Path:
    shutil.copytree(REPO_ROOT / "config", tmp_path / "bundle" / "config")
    return tmp_path / "bundle"


def test_update_replaces_config_but_keeps_own_changes(bundle: Path, tmp_path: Path) -> None:
    home = tmp_path / "home"
    assert prepare_home(home, bundle) == []
    own = home / "config" / "currency.yaml"
    own.write_text(own.read_text("utf-8") + "\n# meine Änderung\n", "utf-8")
    assert prepare_home(home, bundle) == [], "gleiche Programmfassung: eigene Datei bleibt"
    assert "meine Änderung" in own.read_text("utf-8")
    base = bundle / "config" / "base.yaml"
    base.write_text(base.read_text("utf-8") + "\n# Update\n", "utf-8")
    assert prepare_home(home, bundle) == [], "unveränderte Dateien werden still aktualisiert"
    assert "# Update" in (home / "config" / "base.yaml").read_text("utf-8")
    assert "meine Änderung" in own.read_text("utf-8")
    shipped = bundle / "config" / "currency.yaml"
    shipped.write_text(shipped.read_text("utf-8") + "\n# Update\n", "utf-8")
    notes = prepare_home(home, bundle)
    assert len(notes) == 1 and "currency.yaml" in notes[0]
    assert "# Update" in own.read_text("utf-8")
    backup = next((home / "config").glob("currency.eigene-*.bak"))
    assert "meine Änderung" in backup.read_text("utf-8")


def test_keys_are_checked_kept_and_never_shown(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("EODHD_API_KEY=\n# Notiz\n", "utf-8")
    save_keys(tmp_path, {"FRED_API_KEY": f' "{FAKE_FRED}" ', "TIINGO_API_KEY": FAKE_TIINGO})
    assert read_keys(tmp_path) == {"FRED_API_KEY": FAKE_FRED, "TIINGO_API_KEY": FAKE_TIINGO}
    save_keys(tmp_path, {"FRED_API_KEY": "", "TIINGO_API_KEY": "a" * 40})
    assert read_keys(tmp_path)["FRED_API_KEY"] == FAKE_FRED, "leere Eingabe behält den Wert"
    text = (tmp_path / ".env").read_text("utf-8")
    assert "# Notiz" in text and text.count("TIINGO_API_KEY") == 1
    wrong = "geheim-und-falsch"
    with pytest.raises(SetupError) as error:
        save_keys(tmp_path, {"FRED_API_KEY": wrong})
    assert wrong not in str(error.value)
    with pytest.raises(SetupError):
        save_keys(tmp_path, {"TIINGO_API_KEY": "abc\nEVIL=1" + "x" * 20})


def test_import_from_nested_zip_folder(bundle: Path, tmp_path: Path) -> None:
    home = tmp_path / "home"
    prepare_home(home, bundle)
    outer = tmp_path / "alter ordner mit leerzeichen"
    project = outer / "allocation-navigator-main"
    shutil.copytree(bundle / "config", project / "config")
    (project / ".env").write_text(f"FRED_API_KEY={FAKE_FRED}\n", "utf-8")
    (project / "portfolio.csv").write_text("Klasse;Betrag\nGold;1\n", "utf-8")
    (project / "data" / "raw").mkdir(parents=True)
    (project / "data" / "raw" / "x.parquet").write_bytes(b"x")
    done = import_project(f'"{outer}"', home)
    assert done == ["1 API-Schlüssel", "Portfolio", "geladene Daten"]
    assert read_keys(home)["FRED_API_KEY"] == FAKE_FRED
    assert (home / "data" / "raw" / "x.parquet").exists() and (project / ".env").exists()
    for bad in ("", str(tmp_path / "fehlt"), str(home)):
        with pytest.raises(SetupError):
            import_project(bad, home)


def test_progress_is_written_per_step(tmp_path: Path) -> None:
    file = tmp_path / "progress.json"
    run = MonthlyRun(progress=file)
    seen = []
    run.run("Datenabruf", lambda: seen.append(json.loads(file.read_text("utf-8"))) or "ok")
    assert seen[0]["current"] == "Datenabruf" and not seen[0]["finished"]
    run.report(finished=True)
    state = json.loads(file.read_text("utf-8"))
    assert state["finished"] and state["steps"][0]["status"] == "ok"
    assert set(STEPS) >= {"Datenabruf", "Empfehlung", "Monatsbericht"}


def test_background_run_end_to_end(
    demo_project: ProjectPaths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Monatslauf als eigener Prozess: nur einer zugleich, Fortschritt je Schritt, Ergebnis da."""
    monkeypatch.setattr(jobs, "_current", None)
    root = tmp_path / "ordner mit leerzeichen"
    shutil.copytree(demo_project.root, root)
    paths = ProjectPaths(root, demo=True)
    job = jobs.start("monthly", paths)
    assert jobs.start("backtest", paths) is job, "kein zweiter Lauf nebenher"
    seen_running = False
    while job.running:
        seen_running |= job_running(paths)
        assert job.seconds < 400
        time.sleep(0.5)
    assert job.ok, job.error_text()
    assert seen_running and not job_running(paths)
    state = jobs.read_progress(paths)
    # „Weitere Mandate“ läuft nur, wenn es mehr als ein Mandat gibt (E-197).
    assert [s["name"] for s in state["steps"]] == [s for s in STEPS if s != "Weitere Mandate"]
    assert (paths.reports / "monthly_latest.html").exists()


def test_failed_job_shows_its_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "_current", None)
    job = jobs.start("monthly", ProjectPaths(tmp_path, demo=True))  # keine Konfiguration
    job.process.wait(60)
    assert not job.ok and "kein Allokations-Navigator" in job.error_text()


def test_first_start_shows_setup_then_dashboard(
    bundle: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    prepare_home(home, bundle)
    monkeypatch.setattr(jobs, "_current", None)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(home))
    monkeypatch.setenv("NAVIGATOR_DEMO", "0")
    monkeypatch.setenv("FRED_API_KEY", "")
    monkeypatch.setenv("TIINGO_API_KEY", "")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "niemand")
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    assert not at.exception, at.exception
    assert at.subheader[0].value == "Willkommen" and not at.tabs
    next(i for i in at.text_input if i.label.startswith("FRED")).set_value(FAKE_FRED)
    next(b for b in at.button if b.label == "Speichern").click().run()
    assert not at.exception, at.exception
    assert os.environ["FRED_API_KEY"] == FAKE_FRED, "gilt sofort für den nächsten Lauf"
    assert len(at.sidebar.radio[0].options) == 8
    assert any(b.label == "Neue Daten laden" for b in at.sidebar.button)
    assert not any("navigator monthly" in i.value for i in at.info), "keine Terminal-Befehle"


def test_dashboard_is_local_only() -> None:
    flags = dashboard_flags(free_port())
    assert flags["server.address"] == "127.0.0.1"
    assert flags["browser.gatherUsageStats"] is False
    assert flags["server.enableXsrfProtection"] is True


def test_only_the_own_window_gets_access(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fremde Hostnamen (DNS-Rebinding) und Aufrufe ohne Kennwort sehen keine Daten."""
    monkeypatch.delenv("NAVIGATOR_TOKEN", raising=False)
    assert allowed_request("localhost:8501", None) and allowed_request("127.0.0.1:5000", None)
    assert allowed_request("[::1]:8501", None)
    for host in ("evil.example:8501", "127.0.0.1.evil.example:80", "192.168.1.5:8501"):
        assert not allowed_request(host, None)
    monkeypatch.setenv("NAVIGATOR_TOKEN", "richtig")
    assert allowed_request("127.0.0.1:1", "richtig")
    assert not allowed_request("127.0.0.1:1", None)
    assert not allowed_request("127.0.0.1:1", "falsch")
    assert not allowed_request("evil.example", "richtig")


def test_wrong_token_shows_no_data(
    demo_project: ProjectPaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NAVIGATOR_ROOT", str(demo_project.root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    monkeypatch.setenv("NAVIGATOR_TOKEN", "richtig")
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    assert "Kein Zugriff" in at.error[0].value and not at.tabs and not at.button


def test_network_errors_never_contain_keys() -> None:
    """Regression: Bei Verbindungsabbruch stand der FRED-Schlüssel in Meldung und Bericht."""
    client = HttpClient(timeout=1, retries=0)
    url = f"https://127.0.0.1:{free_port()}/fred/series"
    for name in ("api_key", "api_token", "token"):
        with pytest.raises(HttpError) as error:
            client.get(url, params={name: FAKE_FRED, "series_id": "GDP"})
        assert FAKE_FRED not in str(error.value) and "series_id=GDP" in str(error.value)
