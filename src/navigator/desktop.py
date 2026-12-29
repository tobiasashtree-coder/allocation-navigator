"""Windows-Anwendung: eigenes Fenster um das Dashboard, ohne Terminal und Browser.

Der Hauptprozess zeigt das Fenster (WebView2, Teil von Windows). Das Dashboard läuft als
Kindprozess und ist nur auf diesem Rechner erreichbar (127.0.0.1, zufälliger freier Port).
Beim Schließen des Fensters enden Dashboard und Rechenläufe.
"""

from __future__ import annotations

import contextlib
import ctypes
import importlib
import logging
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

from navigator.jobs import cli_command, read_progress
from navigator.paths import ProjectPaths
from navigator.setup_app import APP_NAME, bundle_dir, prepare_home, user_home

log = logging.getLogger(__name__)
STARTUP_SECONDS = 120


def dashboard_flags(port: int) -> dict[str, Any]:
    """Streamlit-Einstellungen, gleich für Terminal und Fenster."""
    return {
        "server.port": port,
        "server.address": "127.0.0.1",
        "server.headless": True,
        "server.enableCORS": True,  # nur Anfragen der eigenen Seite
        "server.enableXsrfProtection": True,
        "server.fileWatcherType": "none",
        "browser.gatherUsageStats": False,
        "client.toolbarMode": "minimal",
        "global.developmentMode": False,
        "theme.base": "light",
        "theme.primaryColor": "#1f6fd0",
        "theme.font": "Hanken Grotesk, sans-serif",
        "theme.textColor": "#17324d",
        "theme.backgroundColor": "#ffffff",
        "theme.secondaryBackgroundColor": "#f3f6f8",
        "theme.borderColor": "#d8e0e6",
        "theme.baseRadius": "7px",
        "theme.headingFontWeights": [700, 700, 650, 650, 650, 650],
        "theme.headingFontSizes": ["2.2rem", "2rem", "1.4rem", "1.15rem", "1rem", "1rem"],
        "theme.dataframeHeaderBackgroundColor": "#f3f6f8",
        "theme.sidebar.backgroundColor": "#17324d",
        "theme.sidebar.secondaryBackgroundColor": "#24435f",
        "theme.sidebar.textColor": "#eef3f7",
        "theme.sidebar.borderColor": "#3b5873",
        "theme.sidebar.primaryColor": "#2f82e6",
    }


def serve(paths: ProjectPaths, port: int) -> None:
    """Startet das Dashboard in diesem Prozess (blockiert bis zum Ende)."""
    from streamlit.web import bootstrap

    os.environ["NAVIGATOR_ROOT"] = str(paths.root)
    os.environ["NAVIGATOR_FRIENDLY_ERRORS"] = "1"
    os.environ["NAVIGATOR_DEMO"] = "1" if paths.demo else "0"
    script = Path(__file__).parent / "dashboard" / "app.py"
    flags = {key.replace(".", "_"): value for key, value in dashboard_flags(port).items()}
    bootstrap.load_config_options(flags)
    bootstrap.run(str(script), False, [], flags)


def free_port() -> int:
    """Ein freier Port auf diesem Rechner."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_until_ready(port: int, process: subprocess.Popen[bytes]) -> bool:
    """Wartet, bis das Dashboard antwortet; ``False``, wenn es abbricht oder zu lange braucht."""
    deadline = time.monotonic() + STARTUP_SECONDS
    while time.monotonic() < deadline and process.poll() is None:
        with contextlib.suppress(OSError):
            url = f"http://127.0.0.1:{port}/_stcore/health"
            with urllib.request.urlopen(url, timeout=2) as answer:
                if answer.status == 200:
                    return True
        time.sleep(0.3)
    return False


def open_when_ready(port: int) -> None:
    """Öffnet den Browser, sobald das Dashboard antwortet (``navigator dashboard``)."""
    for _ in range(STARTUP_SECONDS * 2):
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), 1):
            webbrowser.open(f"http://localhost:{port}")
            return
        time.sleep(0.5)


def stop_tree(process: subprocess.Popen[bytes]) -> None:
    """Beendet das Dashboard samt laufender Rechnung."""
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.call(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    else:
        process.terminate()
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=15)


def job_running(paths: ProjectPaths) -> bool:
    """Läuft gerade ein Monatslauf? (laut Fortschrittsdatei der letzten zwei Stunden)"""
    progress = read_progress(paths)
    fresh = time.time() - float(progress.get("updated", 0)) < 7200
    return bool(progress) and not progress.get("finished") and fresh


def _already_open() -> bool:
    """Zweiter Start unter Windows: vorhandenes Fenster nach vorn holen."""
    if os.name != "nt":
        return False
    windll = getattr(ctypes, "windll")  # noqa: B009 - gibt es nur unter Windows
    windll.kernel32.CreateMutexW(None, False, "Local\\AllokationsNavigator")
    if windll.kernel32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
        return False
    window = windll.user32.FindWindowW(None, APP_NAME)
    if window:
        windll.user32.ShowWindow(window, 9)
        windll.user32.SetForegroundWindow(window)
    return True


def _message(text: str) -> None:
    log.error(text)
    if os.name == "nt":
        getattr(ctypes, "windll").user32.MessageBoxW(None, text, APP_NAME, 0x10)  # noqa: B009
    elif sys.stderr is not None:
        print(text, file=sys.stderr)


LOADING = """<!doctype html><meta charset="utf-8"><body style="font-family:'Segoe UI',sans-serif;
display:flex;align-items:center;justify-content:center;height:95vh;color:#444">
<div style="text-align:center"><h2 style="font-weight:600">Allokations-Navigator</h2>
<p>Wird gestartet. Beim ersten Mal kann das eine Minute dauern.</p></div>"""


def run_window(demo: bool = False) -> int:
    """Startet Dashboard und Fenster; kehrt zurück, wenn das Fenster geschlossen ist."""
    if _already_open():
        return 0
    home = user_home()
    try:
        notes = prepare_home(home, bundle_dir())
        paths = ProjectPaths(home, demo)
        paths.ensure()
    except (OSError, ValueError) as exc:
        _message(f"Der Datenordner lässt sich nicht einrichten.\n\n{exc}")
        return 1
    logging.basicConfig(
        filename=paths.runs / "app.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        encoding="utf-8",
        force=True,
    )
    for note in notes:
        log.warning(note)
    port = free_port()
    command = [*cli_command(), "serve", "--port", str(port), "--root", str(home)]
    if demo:
        command.append("--demo")
    token = secrets.token_urlsafe(32)  # nur dieses Fenster darf das Dashboard öffnen
    server_log = paths.runs / "server.log"
    with server_log.open("wb") as handle:
        server = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=handle,
            stderr=subprocess.STDOUT,
            env={
                **os.environ,
                "NAVIGATOR_DESKTOP": "1",
                "NAVIGATOR_TOKEN": token,
                "PYTHONUTF8": "1",
            },
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    try:
        return _show(server, port, paths, server_log, token)
    finally:
        stop_tree(server)


def _show(
    server: subprocess.Popen[bytes],
    port: int,
    paths: ProjectPaths,
    server_log: Path,
    token: str,
) -> int:
    url = f"http://127.0.0.1:{port}/?t={token}"
    failure = f"Das Programm konnte nicht starten. Einzelheiten stehen in:\n{server_log}"
    webview: Any = None
    with contextlib.suppress(ImportError):
        webview = importlib.import_module("webview")
    if webview is None:  # ohne Fensterbibliothek (Entwicklung unter Linux): Browser
        if not wait_until_ready(port, server):
            _message(failure)
            return 1
        webbrowser.open(url)
        server.wait()
        return 0
    window: Any = webview.create_window(
        APP_NAME,
        html=LOADING,
        width=1280,
        height=800,
        min_size=(800, 560),
        maximized=True,  # passt auf jeden Bildschirm, auch mit Skalierung
        text_select=True,
    )
    state = {"ok": False}

    def load() -> None:
        state["ok"] = wait_until_ready(port, server)
        if state["ok"]:
            window.load_url(url)
        else:
            _message(failure)
            window.destroy()

    def closing() -> bool:
        if state["ok"] and job_running(paths):
            return bool(
                window.create_confirmation_dialog(
                    APP_NAME, "Es läuft noch eine Berechnung. Abbrechen und schließen?"
                )
            )
        return True

    window.events.closing += closing
    try:
        webview.start(load, private_mode=False, storage_path=str(paths.data / "webview"))
    except Exception as exc:  # WebView2 fehlt oder startet nicht: Browser statt Fenster
        log.exception("Fenster nicht verfügbar")
        if not wait_until_ready(port, server):
            _message(failure)
            return 1
        webbrowser.open(url)
        _message(f"Das Fenster ließ sich nicht öffnen ({exc}). Das Programm läuft im Browser.")
        server.wait()
        return 0
    return 0 if state["ok"] else 1
