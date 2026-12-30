"""Bedienung ohne Terminal: Ersteinrichtung, Rechenläufe mit Fortschritt, Ordner öffnen."""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import streamlit as st

from navigator import jobs
from navigator.dashboard import ui
from navigator.dashboard.data import Context
from navigator.mandates import mandates
from navigator.monthly import STEPS
from navigator.reporting.views import snapshot_path
from navigator.settings import read_commercial, save_commercial
from navigator.setup_app import (
    KEYS,
    SetupError,
    check_key,
    import_project,
    read_keys,
    save_keys,
    suggest_projects,
    test_fred_key,
)

START = "Neue Daten laden"
ICONS = {"ok": "✓", "Hinweis": "✓", "Warnung": "!", "Fehler": "✗", "übersprungen": "–"}
FRED_URL = "https://fredaccount.stlouisfed.org/apikeys"
TIINGO_URL = "https://www.tiingo.com/account/api/token"


def allowed_request(host: str | None, token: str | None) -> bool:
    """Lässt nur Aufrufe von diesem Rechner und, in der Anwendung, nur das eigene Fenster zu.

    Die Prüfung des Hostnamens verhindert, dass eine fremde Webseite über umgelenkte
    Namensauflösung (DNS-Rebinding) an das lokale Dashboard kommt. Das Kennwort erzeugt die
    Windows-Anwendung bei jedem Start neu.
    """
    name = (host or "localhost").rsplit(":", 1)[0].strip("[]").lower()
    if name not in ("localhost", "127.0.0.1", "::1"):
        return False
    expected = os.environ.get("NAVIGATOR_TOKEN", "")
    return not expected or secrets.compare_digest(expected.encode(), (token or "").encode())


def open_path(path: Path) -> None:
    """Öffnet Datei oder Ordner mit dem Standardprogramm."""
    if os.name == "nt":
        os.startfile(path)  # type: ignore[attr-defined,unused-ignore]
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


# --------------------------------------------------------------------- Einrichtung
def needs_setup(ctx: Context) -> bool:
    """Ohne FRED-Schlüssel und ohne Ergebnis führt der erste Schritt zur Einrichtung."""
    has_key = bool(read_keys(ctx.paths.root).get("FRED_API_KEY") or os.environ.get("FRED_API_KEY"))
    return not ctx.demo and not has_key and ctx.view("recommend") is None


def _apply_keys(ctx: Context) -> None:
    os.environ.update(read_keys(ctx.paths.root))  # gilt sofort, auch für gestartete Läufe


def key_help() -> None:
    """Drei Schritte zum kostenlosen FRED-Schlüssel."""
    ui.steps(
        [
            (
                "Konto anlegen",
                "Auf fredaccount.stlouisfed.org mit E-Mail-Adresse und Kennwort registrieren. Das "
                "kostet nichts.",
            ),
            (
                "Schlüssel anfordern",
                "Angemeldet „API Keys“ öffnen, „Request API Key“ wählen, als Zweck zum Beispiel "
                "„private portfolio tool“ eintragen und bestätigen.",
            ),
            ("Hier einfügen", "Die 32 Zeichen kopieren, oben einfügen und speichern."),
        ]
    )


def key_form(ctx: Context, name: str) -> bool:
    """Eingabe der API-Schlüssel; ``True`` nach dem Speichern."""
    stored = read_keys(ctx.paths.root)
    hint = {k: "gespeichert, leer lassen zum Behalten" if k in stored else "" for k in KEYS}
    with st.form(name, border=False):
        fred = st.text_input(
            "FRED-Schlüssel (nötig)", type="password", placeholder=hint["FRED_API_KEY"]
        )
        tiingo = st.text_input(
            "Tiingo-Schlüssel (empfohlen, zur Gegenprüfung der Kurse)",
            type="password",
            placeholder=hint["TIINGO_API_KEY"],
        )
        st.caption(
            f"Beide sind kostenlos: [FRED-Schlüssel anzeigen]({FRED_URL}) · "
            f"[Tiingo-Schlüssel anzeigen]({TIINGO_URL}). Sie bleiben auf diesem Rechner."
        )
        if not st.form_submit_button("Speichern", type="primary"):
            return False
    if not fred.strip() and "FRED_API_KEY" not in stored:
        st.error("Bitte den FRED-Schlüssel eintragen.")
        return False
    try:
        if fred.strip():
            with st.spinner("Schlüssel wird geprüft …"):
                known = test_fred_key(check_key("FRED_API_KEY", fred))
            if not known:
                st.session_state["setup_note"] = (
                    "Schlüssel gespeichert. Er konnte gerade nicht geprüft werden; ob er stimmt, "
                    "zeigt der erste Datenlauf."
                )
        save_keys(ctx.paths.root, {"FRED_API_KEY": fred, "TIINGO_API_KEY": tiingo})
    except SetupError as exc:
        st.error(str(exc))
        return False
    _apply_keys(ctx)
    return True


def setup_screen(ctx: Context) -> None:
    """Willkommensseite beim ersten Start."""
    st.subheader("Willkommen")
    st.write(
        "Einmalig einrichten, danach genügt ein Klick im Monat. Hast du den Navigator schon "
        "benutzt, übernimmst du Schlüssel, Portfolio und Daten aus dem bisherigen Ordner."
    )
    st.info(
        "Nutzungsrechte: Einige Kursdaten (Yahoo Finance, Tiingo, AQR) sind nur für private, nicht "
        "gewerbliche Zwecke frei. Family Offices, Stiftungen und Berater brauchen eigene Rechte "
        "oder eigene Kursdateien; wie das geht, steht später auf der Seite „Daten“."
    )
    now = read_commercial(ctx.paths)
    wanted = st.toggle(
        "Ich nutze das Tool gewerblich (Family Office, Stiftung, Beratung)",
        value=now,
        key="setup_commercial",
        help="Private Quellen werden dann gar nicht abgerufen; alle Kurse kommen aus eigenen "
        "Dateien. Das lässt sich jederzeit auf der Seite „Daten“ ändern.",
    )
    if wanted != now:
        save_commercial(ctx.paths, wanted)
    left, right = st.columns(2, gap="large")
    with left, st.container(border=True):
        st.markdown("**Bisherigen Ordner übernehmen**")
        found = [str(p) for p in suggest_projects()]
        choice = ""
        if found:
            choice = st.selectbox("Gefundene Ordner", found)
        typed = st.text_input("Anderer Ordner" if found else "Ordner", placeholder="C:\\...")
        st.caption("Im Explorer: Rechtsklick auf den Ordner, „Als Pfad kopieren“, hier einfügen.")
        if st.button("Übernehmen", type="primary" if found else "secondary"):
            try:
                with st.spinner("Wird kopiert …"):
                    done = import_project(typed or choice, ctx.paths.root)
            except (SetupError, OSError) as exc:
                st.error(str(exc))
            else:
                _apply_keys(ctx)
                st.session_state["setup_note"] = "Übernommen: " + ", ".join(done) + "."
                if read_keys(ctx.paths.root).get("FRED_API_KEY"):
                    st.rerun()
                st.warning(st.session_state["setup_note"] + " Es fehlt noch der FRED-Schlüssel.")
    with right, st.container(border=True):
        st.markdown("**Neu einrichten**")
        if key_form(ctx, "setup_keys"):
            st.rerun()
        with st.expander("Woher bekomme ich den FRED-Schlüssel?"):
            key_help()
    st.markdown("### Worum geht es?")
    ui.explain_video()


# --------------------------------------------------------------------- Rechenläufe
def start_button(ctx: Context, kind: str, label: str, key: str, primary: bool = False) -> None:
    """Knopf für einen Rechenlauf; während eines Laufs gesperrt."""
    job = jobs.current()
    busy = job is not None and job.running
    if st.button(label, key=key, type="primary" if primary else "secondary", disabled=busy):
        jobs.start(kind, ctx.paths)
        st.session_state.pop("job_seen", None)
        st.rerun()


def job_banner(ctx: Context) -> None:
    """Fortschritt des laufenden oder Ergebnis des gerade beendeten Laufs."""
    if note := st.session_state.pop("setup_note", None):
        st.success(note)
    job = jobs.current()
    if job is None:
        return
    if job.running:
        _progress(ctx)
    elif st.session_state.get("job_seen") != job.started:
        _result(ctx, job)


@st.fragment(run_every=2)
def _progress(ctx: Context) -> None:
    job = jobs.current()
    if job is None or not job.running:
        st.rerun()
        return
    minutes, seconds = divmod(int(job.seconds), 60)
    with st.container(border=True):
        st.markdown(f"**{jobs.LABELS[job.kind]} … {minutes}:{seconds:02d} min**")
        if st.button("Abbrechen", key="cancel_job"):
            jobs.stop()
            st.rerun()
        if job.kind != "monthly":
            st.progress(1.0, text="Das dauert einige Minuten.")
            return
        state = jobs.read_progress(ctx.paths)
        done = {s["name"]: s["status"] for s in state.get("steps", [])}
        current = str(state.get("current", "")) or next(iter(STEPS))
        total = len(STEPS) - (len(mandates(ctx.paths)) == 1)  # letzter Schritt nur mit Mandaten
        st.progress(
            min(1.0, (len(done) + float(state.get("share", 0.0))) / total),
            text=f"{STEPS.get(current, current)} (Schritt {len(done) + 1} von {total})"
            + (f": {state['detail']}" if state.get("detail") else ""),
        )
        st.caption(
            "Das Laden der Daten dauert beim ersten Mal zehn bis fünfzehn Minuten. Du kannst das "
            "Programm solange weiter benutzen."
        )


def _result(ctx: Context, job: jobs.Job) -> None:
    if job.cancelled:
        st.info("Abgebrochen. Es gelten weiter die vorhandenen Ergebnisse.")
        st.session_state["job_seen"] = job.started
        return
    steps = jobs.read_progress(ctx.paths).get("steps", []) if job.kind == "monthly" else []
    failed = [s for s in steps if s["status"] == "Fehler"]
    if job.ok:
        st.success("Fertig. Die Ergebnisse sind aktuell.")
    else:
        text = f"{jobs.LABELS[job.kind]}: nicht vollständig gelungen."
        for step in failed:
            text += f"\n\n**{STEPS.get(step['name'], step['name'])}:** {step['message']}"
        if any(s["name"] == "Datenabruf" for s in failed):
            text += (
                "\n\nVorhandene Ergebnisse bleiben erhalten. Bleibt es dabei, den FRED-Schlüssel "
                "links unter „Schlüssel und Datenordner“ prüfen."
            )
        st.error(text)
    if steps or not job.ok:
        with st.expander("Einzelheiten"):
            for s in steps:
                name = STEPS.get(s["name"], s["name"])
                st.markdown(f"{ICONS.get(s['status'], '')} {name}: {s['message'] or s['status']}")
            if not job.ok:
                st.code(job.error_text(), language=None)
    if st.button("Meldung schließen"):
        st.session_state["job_seen"] = job.started
        st.rerun()


# --------------------------------------------------------------------- Seitenleiste
def side_panel(ctx: Context, primary: bool) -> None:
    """Knöpfe für Lauf und Bericht, Einstellungen zu Schlüsseln und Ordner."""
    with st.sidebar:
        start_button(ctx, "monthly", START, "run_monthly", primary)
        report = ctx.paths.reports / "monthly_latest.html"
        if report.exists():
            result = snapshot_path(ctx.paths.reports, "recommend")
            changed = (result if result.exists() else report).stat().st_mtime
            stamp = time.strftime("%d.%m.%Y, %H:%M", time.localtime(changed))
            st.caption(f"Zuletzt gerechnet: {stamp}")
            if st.button("Monatsbericht öffnen"):
                open_path(report)
        if not ctx.demo:
            with st.expander("Schlüssel und Datenordner"):
                if key_form(ctx, "side_keys"):
                    st.success("Gespeichert.")
                if st.button("Datenordner öffnen"):
                    open_path(ctx.paths.root)
