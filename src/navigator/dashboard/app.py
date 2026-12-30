"""Allokations-Navigator: Dashboard mit neun Seiten (Spezifikation 9.4).

Start: ``navigator dashboard [--demo]``. Liest die Schnappschüsse von ``navigator monthly``
(oder der Einzelbefehle). Vorn stehen Lage, Handlungsbedarf und empfohlene Gewichtung; Methode,
Schuldenzyklus und Szenarien liegen in den Experteneinstellungen. Änderungen dort werden nicht
in die Konfiguration geschrieben, sondern als Szenario gerechnet.
"""

from __future__ import annotations

import logging
import os
import re
import signal
import traceback
from collections.abc import Mapping
from functools import partial
from html import escape
from importlib import resources
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yaml

from navigator import jobs
from navigator.allocation.base import WORLD, WORLD_NAME, world_members
from navigator.allocation.chain import QUADRANT_LABELS
from navigator.allocation.influence import levels, split_level
from navigator.allocation.portfolio import RESERVE, TradePlan, read_stamp
from navigator.allocation.profile import (
    FUND_COSTS,
    REAL,
    Suggestion,
    careful_premium,
    expected_range,
    over_limit,
    possible_loss,
    suggest_profile,
)
from navigator.allocation.recommend import (
    BASE_ONLY,
    CURRENCY_NOTE,
    exposure_text,
    month_end,
    variant_label,
)
from navigator.backtest.metrics import metrics_display
from navigator.backtest.run import BASE, BASE_NO_BITCOIN, MAIN
from navigator.config import QUADRANTS
from navigator.dashboard import ui
from navigator.dashboard.control import (
    START,
    allowed_request,
    job_banner,
    needs_setup,
    setup_screen,
    side_panel,
    start_button,
)
from navigator.dashboard.data import (
    BASES,
    Context,
    StaleValues,
    action_plan,
    agreement,
    choose_level,
    choose_pace,
    choose_profile,
    confirm_flow,
    confirm_plan,
    context_from_env,
    delete_private_files,
    funds_table,
    implementation_facts,
    last_stand,
    mandate_overview,
    needs_recompute,
    parse_amounts,
    parse_flow,
    parse_quotas,
    plan_flow,
    portfolio_frame,
    private_files,
    quota_frame,
    recompute,
    refresh_report,
    refresh_values,
    regime_history,
    save_portfolio,
    save_positions,
    scenario,
    stale_values,
    todays_losses,
)
from navigator.dashboard.ui import AQUA, BLUE, GREY, INK, ORANGE, QUADRANT_COLORS, YELLOW
from navigator.data.own import (
    FOLDER,
    US_EQUITY,
    OwnFileError,
    aliases,
    missing_own,
    own_names,
    read_own,
    save_daily,
    save_upload,
    template,
)
from navigator.formatting import de, pct, pp
from navigator.mandates import (
    MandateError,
    active_name,
    create,
    delete,
    mandates,
    rename,
    select,
)
from navigator.orders import (
    choices_made,
    open_suspicious,
    orders_blocked,
    suspicious_unreadable,
)
from navigator.positions import (
    OPEN,
    PositionsError,
    class_names,
    read_depot,
    read_positions,
)
from navigator.positions import from_table as positions_from_table
from navigator.positions import table as positions_table
from navigator.reporting.html import render_html
from navigator.reporting.track import (
    HOW,
    NOT_YET,
    comparison_text,
    money,
    overall,
    overall_markdown,
    own_track,
)
from navigator.reporting.views import (
    REFERENCE_BACKTEST,
    REFERENCE_BITCOIN,
    REFERENCE_DATE,
    REFERENCE_DOUBLES,
    Derivation,
    View,
    allocation_table,
    bundle_table,
    derivation,
    evidence_text,
    headline,
    latest_debt,
    macro_advice,
    profile_statistics_table,
    shown_phases,
    snapshot_path,
    split_returns,
    strength_text,
    tested_with,
    variant_probabilities,
)
from navigator.settings import (
    EQUITY_SPLITS,
    Answers,
    check_exclusions,
    confirm_price,
    implementation_chosen,
    level_labels,
    level_variant,
    profile_chosen,
    read_answers,
    read_commercial,
    save_answers,
    save_commercial,
    settings_problem,
    with_choice,
)
from navigator.setup_app import bundle_dir, restore_config
from navigator.track import drop_last, read_track

COLORS = {**QUADRANT_COLORS, "financial_stress": GREY}
LABELS = {**QUADRANT_LABELS, "financial_stress": "Finanzstress"}
SERIES_COLORS = [ORANGE, BLUE, AQUA, YELLOW, "#ee7fac", "#008a17", "#6a4ce2", "#ec4647", GREY]
FIXED_COLORS = {BASE: ORANGE, MAIN: BLUE, "60/40 (EUR)": GREY, BASE_NO_BITCOIN: YELLOW}


def strategy_color(name: str, names: list[str]) -> str:
    """Feste Farbe für die wichtigsten Strategien, die übrigen Farben reihum für den Rest."""
    if name in FIXED_COLORS:
        return FIXED_COLORS[name]
    rest = [n for n in names if n not in FIXED_COLORS]
    free = [c for c in SERIES_COLORS if c not in FIXED_COLORS.values()]
    return free[rest.index(name) % len(free)]


METHODS = {"ab": "A mit Bestätigung durch B", "a": "nur Methode A", "b": "nur Methode B"}
COUNTRIES = {
    "US": "USA",
    "DE": "Deutschland",
    "FR": "Frankreich",
    "IT": "Italien",
    "JP": "Japan",
    "GB": "Großbritannien",
    "CN": "China",
}
SHORT = {
    "disinflationary_boom": "Disinfl.<br>Aufschwung",
    "reflation": "Reflation",
    "deflationary_bust": "Deflat.<br>Rezession",
    "stagflation": "Stagflation",
}
SHORT_WORDS = {
    "Disinflationärer Aufschwung": "Aufschwung",
    "Reflation / Überhitzung": "Überhitzung",
    "Deflationäre Rezession": "Rezession",
}
LIGHT_STYLE = {
    "grün": "color:#0a8a1c;font-weight:600",
    "rot": "color:#dc3c3d;font-weight:600",
}
log = logging.getLogger(__name__)
METHOD_NAMES = {
    "a": "Makrodaten, USA und Eurozone (Methode A)",
    "b": "Statistikmodell, USA (Methode B)",
}
BACKTEST = "Backtest rechnen (einige Minuten)"
OUTDATED = "Dieses Ergebnis stammt aus einer früheren Programmfassung. Bitte neu rechnen: „{}“."


def _cell(value: float, digits: int) -> str:
    """Zahl für die Tabelle: Komma, Tausenderpunkt, nie „−0,0“."""
    if pd.isna(value):
        return ""
    text = f"{round(float(value), digits) + 0.0:,.{digits}f}"
    return text.translate(str.maketrans(",.-", ".,−"))


def _percent_slider(
    box: Any, label: str, low: float, high: float, step: float, value: float
) -> float:
    """Schieberegler in Prozent mit deutschem Komma; Ergebnis als Anteil."""
    options = [round(low + i * step, 4) for i in range(round((high - low) / step) + 1)]
    current = min(options, key=lambda x: abs(x - value * 100))
    picked = box.select_slider(
        label, options, value=current, format_func=lambda x: f"{de(x, 1).removesuffix(',0')} %"
    )
    return float(picked) / 100


def show(
    table: pd.DataFrame,
    digits: Mapping[str, int] | int = 1,
    index: bool = False,
    wrap: bool = False,
    **kwargs: Any,
) -> None:
    """Tabelle mit deutschem Zahlenformat und farbiger Ampel."""
    style = table.style
    for column in table.columns:
        if pd.api.types.is_numeric_dtype(table[column]):
            n = digits if isinstance(digits, int) else digits.get(str(column), 1)
            style = style.format(partial(_cell, digits=n), subset=[column])
    if "Ampel" in table.columns:
        style = style.map(lambda v: LIGHT_STYLE.get(str(v).split(" ")[0], ""), subset=["Ampel"])
    if wrap or "Begründung" in table.columns:  # feste Tabelle: Nur dort brechen lange Texte um
        st.table(style if index else style.hide(axis="index"))
        return
    st.dataframe(
        style, width="stretch", height=35 * len(table) + 38, hide_index=not index, **kwargs
    )


def regime_bands(series: pd.Series, name: str) -> go.Figure:
    """Zeitstrahl mit farbigen Regime-Bändern."""
    fig = go.Figure()
    clean = series.dropna()
    for regime, color in COLORS.items():
        mask = clean == regime
        if mask.any():
            fig.add_trace(
                go.Bar(
                    x=clean.index[mask],
                    y=[1] * int(mask.sum()),
                    marker={"color": color, "line": {"width": 0}},
                    name=LABELS[regime],
                    width=31 * 24 * 3600 * 1000,
                    hovertemplate="%{x|%m/%Y}<extra>" + LABELS[regime] + "</extra>",
                )
            )
    fig.update_layout(
        barmode="stack",
        height=190,
        title=name,
        yaxis={"visible": False},
        margin={"t": 40, "b": 10, "l": 0, "r": 0},
        bargap=0,
        legend={"orientation": "h", "y": -0.25},
    )
    return fig


# ----------------------------------------------------------------- Seitenleiste
def mandate_panel(ctx: Context, busy: bool) -> None:
    """Mandat wählen, anlegen oder umbenennen (E-192)."""

    def switched() -> None:
        """Getippte Werte und Szenarien gehören zum bisherigen Mandat."""
        page = st.session_state.get("last_page")
        round_ = st.session_state.get("portfolio_round", 0) + 1
        for key in list(st.session_state):
            if key not in ("page", "job_seen"):
                del st.session_state[key]
        st.session_state["last_page"], st.session_state["portfolio_round"] = page, round_
        st.rerun()

    known = mandates(ctx.paths)
    active = ctx.paths.mandate if ctx.paths.mandate in known else ""
    if len(known) > 1:
        picked = st.sidebar.selectbox(
            "Mandat",
            list(known),
            index=list(known).index(active),
            format_func=lambda k: known[k],
            disabled=busy,
            key=f"mandate_{active}_{len(known)}",
        )
        if picked != active:
            select(ctx.paths, str(picked))
            switched()
    with st.sidebar.expander("Mandate und Depots"):
        st.caption(
            "Jedes Mandat hat eigenes Profil, Portfolio und eigene Berichte. Die Marktdaten teilen "
            "sich alle; „Neue Daten laden“ rechnet alle Mandate."
        )
        name = st.text_input("Name", placeholder="zum Beispiel Stiftung Muster", key="mandate_name")
        new = st.button("Neu anlegen", disabled=busy, key="mandate_new")
        change = bool(active) and st.button("Umbenennen", disabled=busy, key="mandate_rename")
        gone = False
        if active and st.checkbox(f"„{known[active]}“ entfernen", key="mandate_confirm"):
            st.caption("Die Dateien bleiben umbenannt im Datenordner unter „mandate“ erhalten.")
            gone = st.button("Endgültig aus der Liste entfernen", disabled=busy, key="mandate_del")
        try:
            if new:
                create(ctx.paths, name)
                switched()
            if change:
                rename(ctx.paths, name)
                switched()
            if gone:
                delete(ctx.paths)
                switched()
        except MandateError as exc:
            st.error(str(exc))


def sidebar(ctx: Context) -> dict[str, Any]:
    """Experteneinstellungen; Änderungen werden als Szenario gekennzeichnet."""
    cfg = ctx.config
    target = cfg.base.outputs["target_weights"]
    main = str(cfg.base.outputs.get("main_variant", "ab"))
    currencies = ["EUR", "USD", "CHF", "GBP"]
    start = split_level(main.removesuffix("+overlay"))[0]
    start = start if start in METHODS else "ab"  # „Ohne“ ist eine Stufe, keine Methode
    box = st.sidebar.expander("Experteneinstellungen")
    box.caption("Für die normale Nutzung nicht nötig. Voreingestellt ist die Hauptempfehlung.")
    method = box.selectbox(
        "Methode",
        list(METHODS),
        index=list(METHODS).index(start),
        format_func=lambda k: METHODS[k],
    )
    show_overlay = box.toggle(
        "Schuldenzyklus einbeziehen",
        value=main.endswith("+overlay"),
        help="Verschiebt Gewichte nach der manuellen Einschätzung in config/debt_cycle.yaml.",
    )
    if show_overlay and ("@" in main or main == BASE_ONLY):
        box.caption("Mit Schuldenzyklus gilt die Stufe „Zurückhaltend“; deine Stufe pausiert.")
    strength = _percent_slider(
        box, "Stärke des Schuldenzyklus", 0, 100, 5, float(cfg.debt_cycle.overlay_strength)
    )
    base_method = box.selectbox("Basisallokation", list(BASES), format_func=lambda k: BASES[k])
    te = _percent_slider(
        box, "Tracking Error höchstens", 0.5, 8, 0.5, float(target["tracking_error_max"])
    )
    currency = box.selectbox("Basiswährung", currencies, index=currencies.index(cfg.currency.base))
    changed = (
        abs(strength - cfg.debt_cycle.overlay_strength) > 1e-9
        or base_method != "risk_parity"
        or abs(te - float(target["tracking_error_max"])) > 1e-9
        or currency != cfg.currency.base
    )
    run = False
    if changed:
        st.sidebar.warning("Einstellungen weichen von der Konfiguration ab: Szenario.")
        run = st.sidebar.button("Szenario berechnen")
    desktop = os.environ.get("NAVIGATOR_DESKTOP") == "1"  # dort endet es mit dem Fenster
    if not desktop and st.sidebar.button("Programm beenden"):
        jobs.stop()
        st.sidebar.success("Programm beendet. Dieses Fenster kann geschlossen werden.")
        os.kill(os.getpid(), signal.SIGTERM)
    return {
        "variant": main
        if method == start and not show_overlay
        else f"{method}{'+overlay' if show_overlay else ''}",
        "changed": changed,
        "run": run,
        "scenario": (float(strength), str(base_method), float(te), str(currency)),
    }


# ----------------------------------------------------------------- Reiter
def page_overview(ctx: Context, rec: View | None, variant: str) -> None:
    suspicious_prices(ctx)
    if len(mandates(ctx.paths)) > 1:
        with st.expander("Alle Mandate", expanded=True, key="mandate_table"):
            ui.comparison(
                [tuple(row) for row in mandate_overview(ctx).itertuples(index=False)],
                ("Profil", "Stichtag", "Was ist zu tun?"),
                text=True,
            )
    if rec is None:
        return
    v = rec.values
    stamp = pd.Timestamp(str(v["asof"]))
    currency = str(v["base_currency"])
    if v.get("scenario"):
        st.warning(f"SZENARIO (nicht die Konfiguration): {v['scenario']}")
    if stamp < month_end(None):
        st.warning(
            f"Seit dem Stichtag ist ein weiterer Monat abgeschlossen. Für den Stand "
            f"{month_end(None):%d.%m.%Y} bitte links auf „{START}“ klicken."
        )
    chosen_all = choices_made(ctx.config, ctx.paths)
    broken = [k for k, ok in v["checks"][variant].items() if not ok]
    if broken:
        st.error(
            f"**Diese Empfehlung nicht umsetzen.** Prüfung verletzt: {', '.join(broken)}. Bitte "
            "unter „Mein Profil“ Quoten und Ausschlüsse ändern."
        )
    if not v.get("scenario") and not chosen_all:
        ask_choices(ctx, rec)
    stop = orders_blocked(ctx.config, ctx.paths, v["checks"][variant], v)
    if chosen_all and not v.get("scenario") and (text := fit_warning(ctx, ctx.config.base.profile)):
        st.warning(f"{text} Unter „Mein Profil“ kannst du Profil oder Angaben ändern.")
    name = f"{mandate}: " if (mandate := active_name(ctx.paths)) else ""
    if v["notes"]:
        st.warning("**Daten nicht vollständig aktuell.** " + " ".join(v["notes"]))
    st.html(
        f'<p class="nv-date">{escape(name)}Empfehlung zum Stichtag {stamp:%d.%m.%Y}, Profil '
        f"{escape(str(v['profile_text']))}</p>"
    )
    if variant != str(ctx.config.base.outputs["main_variant"]):
        st.info(
            f"Angezeigt wird die Variante „{variant_label(variant)}“ aus den "
            "Experteneinstellungen, nicht die Hauptempfehlung."
        )
    todo, target, reason = st.tabs(
        ["Was ist zu tun?", "Empfohlene Gewichtung", "Lage und Backtest"],
        key="overview_tab",
        on_change="rerun",  # die Auswahl bleibt, wenn sich darüber etwas ändert
    )
    with todo:
        if v.get("scenario"):
            st.info("Zu einem Szenario gibt es keine Aufträge.")
        else:
            section_portfolio(ctx, rec, variant, currency, stop)
    with target:
        failed = [k for k, ok in v["checks"][variant].items() if not ok]
        ui.facts(
            {
                "Aktienanteil": pct(group_share(ctx, rec, variant, "Aktien")),
                **(
                    {}
                    if variant == BASE_ONLY
                    else {"Anders verteilt als die Basis": pct(v["active_share"][variant])}
                ),
                **(
                    {}
                    if variant.partition("+")[0] in (BASE_ONLY, "a", "b")
                    else {
                        "Stärke der Anpassung" if "@" in variant else "Einigkeit der Methoden": pct(
                            v["strength"][variant], 0
                        )
                    }
                ),
                "Geschätzte Schwankung pro Jahr": pct(v["volatility"][variant]),
                "Prüfungen": "eingehalten" if not failed else "VERLETZT: " + ", ".join(failed),
            }
        )

        typed = st.text_input(
            f"Anlagebetrag in {currency} (optional)",
            placeholder="zum Beispiel 250.000",
            width=340,
        )
        amount = None
        try:
            amount = float(parse_amounts(pd.Series([typed])).iloc[0]) or None
        except ValueError as exc:
            st.error(str(exc))
        if amount:
            st.caption(f"Gerechnet mit {ui.thousands(amount, 2)} {currency}.")
        funds, cost = funds_table(ctx, rec, variant)
        groups = {k: a.group for k, a in ctx.config.universe.assets.items()}
        weights = bundle_table(allocation_table(rec, variant, amount), ctx.config)
        plain = variant == BASE_ONLY
        st.html(ui.weights_table(weights, groups | {WORLD: "Aktien"}, currency, plain))
        st.caption(
            (
                ""
                if plain
                else "Ampel: grün = mindestens 1 Prozentpunkt über der Basis, rot = mindestens 1 "
                "darunter, "
                "Pfeil = Veränderung zum Vormonat. "
            )
            + "Summen und Abweichungen sind einzeln gerundet und "
            "können "
            "deshalb um 0,1 abweichen. Das Tool setzt eine Methode um; es ist keine "
            "Anlageberatung."
        )
        with st.expander("Womit umsetzen? Ein Beispiel je Klasse"):
            st.write(
                "Ein in Deutschland handelbares Produkt je Klasse, wo möglich thesaurierend. "
                "Beispiele und keine Empfehlung: Kosten, Handelbarkeit und Steuern vor dem Kauf "
                "selbst prüfen."
            )
            show(funds, {"Ziel %": 1}, wrap=True)
            if currency != "EUR":
                st.warning(
                    f"Die Beispiele passen zu EUR als Basiswährung. Für {currency} brauchst du bei "
                    f"abgesicherten Anleihen eine Anteilsklasse, die gegen {currency} absichert."
                )
            if cost is not None:
                st.caption(
                    f"Laufende Kosten dieser Mischung grob {de(cost, 2)} % pro Jahr (Angaben vom "
                    "29.12.2026). Im Backtest sind Fondskosten nur enthalten, wo echte Fonds als "
                    "Datenreihe dienen."
                )
        for note in v["target_notes"][variant]:
            st.info(note)
    with reason:
        left, right = st.columns([1.35, 1], gap="large")
        with left:
            ui.hero(
                "",
                headline(rec, variant, ctx.config),
                str(v["situations"][variant]),
                evidence_text(ctx.view("backtest"), ctx.config, variant)
                + (
                    ""
                    if currency == ctx.config.currency.base
                    else f" Der Backtest wurde in {ctx.config.currency.base} gerechnet."
                ),
            )
            level_choice(ctx, rec, variant)
        with right:
            points = {"a": variant_probabilities(rec, variant if "@" in variant else "ab")}
            if "b" in rec.tables["probs"].columns:
                points["b"] = rec.tables["probs"]["b"]
            st.html(ui.quadrant_map(points, METHOD_NAMES))
        if variant.endswith("+overlay") and not debt_measured(ctx):
            st.warning(
                "Für den Schuldenzyklus liegen zurzeit keine aktuellen Messwerte vor. Die "
                "Verschiebung beruht allein auf der manuellen Einschätzung in "
                "config/debt_cycle.yaml."
            )


IMPLEMENTATION_TEXT = {
    "risiko": "Verteilt nur nach Risiko, nicht nach Marktgröße.",
    "markt": "Aktien wie im Weltmarkt: 62 % USA, 22 % Europa, 10 % Schwellenländer, 6 % Japan.",
    "einfach": "Wie Weltmarkt, Positionen unter 3 % gehen in verwandten Anlagen auf. Die "
    "Schwelle macht das Ergebnis empfindlich für kleine Rechenunterschiede.",
    "kompakt": "Ein Weltfonds und ein Fonds je Untergruppe; verwandte Fonds, die du schon hast, "
    "darfst du behalten. Für Privatanleger meist am praktischsten.",
}
EM_TEXT = (
    " Schwellenländer wiegen hier mehr als die USA. Das folgt aus der Bauart (sie sind in zwei "
    "Umfeldern eingeplant), nicht aus einer besseren Aussicht."
)


def implementation_captions(
    ctx: Context, profile: str | None = None, exclude: list[str] | None = None
) -> list[str]:
    """Erklärung je Umsetzung mit den Zahlen der aktuellen Auswahl (E-156)."""
    facts = implementation_facts(ctx, profile, exclude)
    out = []
    for key in EQUITY_SPLITS:
        text = IMPLEMENTATION_TEXT[key]
        if key == "einfach" and not ctx.demo:
            text += " Im Referenzlauf ergaben sie 5,3 bis 5,8 % pro Jahr seit 2008."
        if key in facts:
            f = facts[key]
            text = (
                f"**{f.count} Positionen, Schwankung {pct(f.volatility)}**, größte: {f.largest} "
                f"{pct(f.weight, 0)}. {text}"
            )
            if key == "einfach" and "markt" in facts and f.count == facts["markt"].count:
                text += " Bei deiner Auswahl ändert das zurzeit nichts an der Zahl der Positionen."
            if key == "risiko" and f.em_over_us:
                text += EM_TEXT
        out.append(text.replace(" %", "\u00a0%"))
    return out


def split_history(ctx: Context) -> str:
    """Rückblick je Umsetzung in einem Satz, auch wenn er gegen eine Umsetzung spricht."""
    own = ctx.view("backtest")
    returns = split_returns(own)
    if not returns:
        return ""
    shown = ", ".join(f"{EQUITY_SPLITS[k].split(':')[0]} {pct(x)}" for k, x in returns.items())
    known = ctx.config.base.profiles
    tested = str(own.values.get("profile")) if own is not None and own.current else "ausgeglichen"
    label = known[tested].label if tested in known else tested
    text = (
        f"Rendite der Basis pro Jahr seit 2008 beim Profil {label}: {shown}. Das sagt wenig über "
        "die Zukunft."
    )
    return text.replace(" %", "\u00a0%")


def profile_questions(ctx: Context, rec: View | None) -> Suggestion | None:
    """Drei Fragen zu Verlust, Rendite und Dauer; liefert den Vorschlag."""
    history = profile_statistics_table(ctx.view("backtest"))
    cash = float("nan") if rec is None else float(rec.values.get("cash_rate") or float("nan"))
    stored = read_answers(ctx.paths)
    losses, spans = [5, 10, 15, 20, 25, 30, 40, 50, 60], [1, 3, 5, 8, 12, 20]
    returns = [x / 2 for x in range(21)]
    columns = st.columns(3, gap="large")
    loss = columns[0].select_slider(
        "Welchen Rückgang hältst du aus, ohne zu verkaufen?",
        losses,
        value=stored.loss if stored and stored.loss in losses else 15,
        format_func=lambda x: f"{x} %",
        key="q_loss",
    )
    wanted = columns[1].select_slider(
        "Welche Rendite brauchst du pro Jahr, vor Steuern und Inflation?",
        returns,
        value=stored.wanted if stored and stored.wanted in returns else 4.0,
        format_func=lambda x: f"{de(x, 1)} %",
        key="q_ret",
        help="Wer die Kaufkraft erhalten will, zählt die Inflation dazu. Eine Stiftung, die jedes "
        "Jahr 2 % ausschüttet und mit 2 % Inflation rechnet, braucht also 4 %.",
    )
    years = columns[2].select_slider(
        "Wie viele Jahre kann das Geld liegen bleiben?",
        spans,
        value=stored.years if stored and stored.years in spans else 8,
        key="q_years",
    )
    if history.empty:
        st.info("Kennzahlen je Profil liegen nach dem ersten Backtest vor.")
        return None
    proposal = suggest_profile(
        ctx.config, history, loss / 100, wanted / 100, years, cash, todays_losses(ctx)
    )
    same = stored is not None and (stored.loss, stored.wanted, stored.years) == (
        loss,
        wanted,
        years,
    )
    if not same:  # ein Vorschlag erscheint nur zu Angaben, die der Anleger bestätigt hat
        label = "Vorschlag zeigen" if stored is None else "Neuen Vorschlag zeigen"
        if st.button(label, key="q_show"):
            day = f"{pd.Timestamp.now():%Y-%m-%d}"
            save_answers(
                ctx.paths,
                Answers(int(loss), float(wanted), int(years), day, proposal.profile or ""),
            )
            refresh_report(ctx)
            st.rerun()
        st.caption("Stell die drei Regler auf deine Lage ein. Deine Angaben werden gespeichert.")
        return None
    if proposal.profile is None:
        st.warning(proposal.conflict)
    else:
        chosen = ctx.config.base.profiles[proposal.profile]
        text = f"Vorschlag: **{chosen.label}** ({chosen.text})."
        if proposal.conflict:
            st.warning(f"{text} {proposal.conflict}")
        else:
            st.success(text)
    return proposal


def fit_warning(
    ctx: Context,
    profile: str,
    split: str | None = None,
    exclude: list[str] | None = None,
) -> str:
    """Warnung, wenn ein Profil die eigenen Angaben zu Rückgang oder Dauer überschreitet (E-208)."""
    history = profile_statistics_table(ctx.view("backtest"))
    if history.empty:
        return ""
    today = todays_losses(ctx, split, exclude)
    return ui.nbsp(over_limit(ctx.config, history, profile, read_answers(ctx.paths), today))


def ask_choices(ctx: Context, rec: View) -> None:
    """Lässt den Nutzer einmal bewusst wählen, ohne Vorauswahl (E-138, E-146, E-172)."""
    base = ctx.config.base
    known, profiles = level_labels(ctx.config), base.profiles
    with st.container(border=True):
        st.markdown("### Drei Entscheidungen vorab")
        st.caption("Alles kannst du später jederzeit ändern. Aufträge zeigt das Tool erst danach.")
        st.markdown("**1. Wie viel Risiko passt zu dir?**")
        proposal = profile_questions(ctx, rec)
        if proposal is not None and proposal.profile is not None and proposal.reasons:
            st.caption(proposal.reasons[0])
        history = profile_statistics_table(ctx.view("backtest"))
        picked = st.radio(
            "Dein Profil",
            list(profiles),
            index=list(profiles).index(base.profile) if profile_chosen(ctx.paths) else None,
            format_func=lambda k: f"{profiles[k].label}: {profiles[k].text}",
            captions=[
                f"Größter Rückgang seit 1973 rund {pct(-history.loc[k, 'Größter Verlust'], 0)}, "
                f"mindestens {profiles[k].min_years} Jahre Zeit"
                if k in history.index
                else f"Mindestens {profiles[k].min_years} Jahre Zeit"
                for k in profiles
            ],
            key="first_profile",
        )
        left, right = st.columns(2, gap="large")
        split = left.radio(
            "**2. Wie willst du umsetzen?**",
            list(EQUITY_SPLITS),
            index=list(EQUITY_SPLITS).index(base.equity_split)
            if implementation_chosen(ctx.paths)
            else None,
            format_func=lambda k: EQUITY_SPLITS[k],
            captions=implementation_captions(ctx, picked, base.exclude),
            key="first_split",
        )
        left.caption(split_history(ctx))
        level = right.radio(
            "**3. Soll die Wirtschaftslage die Gewichte verschieben?**",
            list(known),
            index=None,
            format_func=lambda k: known[k],
            captions=[LEVEL_CHOICE[k] for k in known],
            key="first_level",
        )
        right.caption(evidence_text(ctx.view("backtest"), ctx.config, "ab"))
        if advice := macro_advice(ctx.view("backtest")):
            right.info(advice)
        if picked is not None and (text := fit_warning(ctx, str(picked), split, base.exclude)):
            st.warning(text)
        missing = [
            name
            for name, value in (("Profil", picked), ("Umsetzung", split), ("Makro-Einfluss", level))
            if value is None
        ]
        if missing:
            st.caption(f"Noch offen: {', '.join(missing)}.")
        ready = not missing
        if st.button("So einrichten", type="primary", disabled=not ready):
            try:
                with st.spinner("Empfehlung wird neu gerechnet …"):
                    choose_profile(ctx, str(picked), base.exclude, str(split))
                    choose_level(ctx, str(level))
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.rerun()


LEVEL_CHOICE = {
    "ohne": "Nur die Basis deines Profils. Am wenigsten Aufwand.",
    "zurueckhaltend": "Kleine Verschiebungen bei klaren, übereinstimmenden Signalen.",
    "ausgewogen": "Mittlere Verschiebungen.",
    "stark": "Große Verschiebungen, höheres Risiko gegenüber der Basis.",
}
LEVEL_TEXT = {
    "ohne": "Keine Verschiebung nach der Makrolage: Es gilt die Basis deines Profils.",
    "zurueckhaltend": "Nur deutliche und übereinstimmende Signale verschieben Gewichte.",
    "ausgewogen": "Unsicherheit bremst nur einmal statt zweimal. Im Durchschnitt der "
    "Vergangenheit verschob das rund anderthalbmal so viel.",
    "stark": "Wie „Ausgewogen“, aber jedes Signal wirkt doppelt. Im Durchschnitt der "
    "Vergangenheit verschob das rund zweieinhalbmal so viel.",
}


def level_choice(ctx: Context, rec: View, variant: str) -> None:
    """Auswahl des Makro-Einflusses; entfällt, wenn eine andere Variante angezeigt wird."""
    main = str(ctx.config.base.outputs["main_variant"])
    if variant != main:
        return
    known = level_labels(ctx.config)
    current = next(k for k in known if level_variant(ctx.config, k) == main)
    st.html("<div style='height:.6rem'></div>")
    choice = st.segmented_control(
        "Makro-Einfluss",
        list(known),
        default=current,
        format_func=lambda k: known[k],
        key=f"level_{current}",
        help="Wie stark die Sicht auf Wachstum und Inflation die Gewichte verschiebt. Die Wahl "
        "gilt auch für den Monatsbericht.",
    )
    st.caption(LEVEL_TEXT.get(current, ""))
    shares = rec.values["active_share"]
    now = {known[k]: shares.get(level_variant(ctx.config, k)) for k in known if k != "ohne"}
    st.caption(
        "Zurzeit anders verteilt als die Basis: "
        + ", ".join(f"{k} {ui.nbsp(pct(x))}" for k, x in now.items() if x is not None)
        + "."
    )
    if choice is not None and choice != current:
        choose_level(ctx, str(choice))
        st.rerun()


def ask_fresh_values(ctx: Context, rec: View, stale: StaleValues) -> None:
    """Bittet um aktuelle Beträge, bevor es eine Auftragsliste gibt (E-169)."""
    st.warning(
        f"{stale.text} Bitte unter „Mein Portfolio“ die heutigen Werte aus deinem Depot eintragen; "
        "danach steht hier die Auftragsliste."
    )
    base = ctx.config.currency.base
    choices = {}
    if stale.rate is not None:
        choices[f"Beträge in {base} umrechnen (Kurs {de(stale.rate, 4)})"] = False
    elif stale.months > 0:
        choices["Mit den Monatsrenditen der Klassen schätzen"] = False
    if stale.currency_ok:
        choices["Die Werte stimmen noch"] = True
    for column, (label, keep) in zip(st.columns(2), choices.items(), strict=False):
        if column.button(label, key=f"fresh_{keep}"):
            try:
                refresh_values(ctx, rec, stale, keep)
            except ValueError as exc:
                st.error(str(exc))
            else:
                fresh_editor()
                st.rerun()


def choose_transition(ctx: Context, rec: View, plan: TradePlan) -> None:
    """Umstieg in Schritten oder auf einmal, wenn die Umschlaggrenze bremst (E-178)."""
    if not (plan.capped or plan.at_once):
        return
    quarter = float(ctx.config.base.outputs["target_weights"].get("turnover_max_quarter", 0.20))
    steps = "In Schritten"
    if plan.arrival is not None:
        steps += f" bis {plan.arrival:%d.%m.%Y}"
    choice = st.radio(
        "**Wie schnell willst du umstellen?**",
        [False, True],
        index=int(plan.at_once),
        format_func=lambda x: "Auf einmal" if x else steps,
        captions=[
            f"Höchstens {pct(quarter, 0)} des Vermögens je Quartal"
            + (", dazu sofort die Verkäufe nach deinen Vorgaben" if plan.violations else "")
            + ". Steuern und Kaufzeitpunkte verteilen sich, das Risiko passt aber erst am Ende.",
            "Risiko und Aufteilung passen sofort. Steuern auf Gewinne fallen auf einmal an. Gilt "
            "nur für dieses Quartal.",
        ],
        key=f"pace_{plan.at_once}",
    )
    if choice != plan.at_once:
        choose_pace(ctx, rec, bool(choice))
        st.rerun()


def suspicious_prices(ctx: Context) -> None:
    """Auffällige Kurse des letzten Laufs: zeigen und bestätigen lassen (E-163)."""
    found = open_suspicious(ctx.config, ctx.paths)
    if suspicious_unreadable(ctx.paths):
        st.warning(
            "Die Liste der auffälligen Kurse ist beschädigt. Bitte links auf "
            f"„{START}“ klicken und vorher nicht handeln."
        )
    if not found:
        return
    names = {k: a.name for k, a in ctx.config.universe.assets.items()}
    blocking = any(x.blocking for x in found)
    with st.container(border=True):
        (st.error if blocking else st.warning)(
            "**Auffällige Kurse.** "
            + (
                "Solange sie nicht bestätigt sind, entsteht keine neue Empfehlung."
                if blocking
                else "Die Empfehlung ist damit gerechnet. Bitte vor dem Handeln prüfen."
            )
        )
        for x in found:
            left, right = st.columns([4, 1], vertical_alignment="center")
            left.write(f"{names[x.asset]}, {x.month}: {pct(x.value, 1, True)} ({x.reason})")
            if right.button("Kurs stimmt", key=f"price_{x.key}"):
                confirm_price(ctx.paths, x.key)
                st.rerun()
        st.caption(
            f"Stimmt ein Kurs nicht: eigene Kursdatei berichtigen oder die Anlage unter „Mein "
            f"Profil“ ausschließen. Danach links auf „{START}“ klicken."
        )


def stand_text(ctx: Context) -> str:
    """Von wann die gespeicherten Beträge sind."""
    if not ctx.paths.portfolio.exists():
        return ""
    return f"Stand der gespeicherten Werte: {read_stamp(ctx.paths.portfolio).day:%d.%m.%Y}. "


def fresh_editor() -> None:
    """Verwirft getippte Werte; sonst überdeckten sie das neu gespeicherte Portfolio."""
    st.session_state["portfolio_round"] = st.session_state.get("portfolio_round", 0) + 1


def section_portfolio(ctx: Context, rec: View, variant: str, currency: str, stop: str = "") -> None:
    """Handlungsbedarf zum eigenen Portfolio und Eingabe des Portfolios."""
    frame, error = portfolio_frame(ctx)
    exists = ctx.paths.portfolio.exists()
    if error:
        st.error(f"Portfolio nicht lesbar: {error}")
    elif not exists:
        st.write(
            "Trag unter „Mein Portfolio“ ein, was du heute besitzt. Dann steht hier, was du kaufen "
            "und verkaufen müsstest."
        )
    elif stop:
        st.info(stop)
    elif (stale := stale_values(ctx, rec)) is not None:
        ask_fresh_values(ctx, rec, stale)
    else:
        plan = action_plan(ctx, rec, variant)
        assert plan is not None
        for text in plan.violations:
            first = "unterschritten" not in text
            st.error(
                text
                + (
                    " Der Verkauf dafür steht in der Liste; die Umschlaggrenze kürzt ihn nicht."
                    if first
                    else " Die Käufe dafür stehen in der Liste."
                )
            )
        if plan.risk is not None and plan.risky:
            st.error(f"**{plan.risk.headline}.** {plan.risk.text}")
        choose_transition(ctx, rec, plan)
        box = st.warning if plan.urgent else st.info if plan.needed else st.success
        box(ui.nbsp(plan.message))
        if plan.risk is not None and not plan.risky:
            st.caption(plan.risk.text)
        for note in plan.notes:
            if not note.startswith("In Schritten"):  # steht schon bei der Auswahl darüber
                st.caption(note)
        moves = plan.table[plan.table["Aktion"] != "–"] if plan.needed else plan.table
        columns = {
            "Klasse": [str(n).split(" (")[0] for n in moves["Klasse"]],
            "Aktion": moves["Aktion"],
        }
        if "Betrag" in moves.columns:
            columns[f"Betrag {currency}"] = moves["Betrag"].abs()
        columns |= {
            "Neu %": moves["Neu"] * 100,
            "Ziel %": moves["Ziel"] * 100,
            "Ist %": moves["Ist"] * 100,
        }
        columns["Fonds (eigener oder Beispiel)"] = moves["ISIN"].to_numpy()
        trades = pd.DataFrame(columns)
        if plan.needed:
            if currency != "EUR":
                st.caption(
                    f"Die ISIN gelten für Euro. Für {currency} brauchst du bei abgesicherten "
                    "Anleihen "
                    f"eine Anteilsklasse, die gegen {currency} absichert."
                )
            st.html(ui.order_table(moves, currency))
            names = {str(k): str(n).split(" (")[0] for k, n in moves["Klasse"].items()}
            done = st.pills(
                "Nur einen Teil ausgeführt? Erledigte Aufträge antippen:",
                list(names),
                format_func=lambda k: names[k],
                selection_mode="multi",
                key=f"orders_{st.session_state.get('portfolio_round', 0)}",
            )
            st.caption(
                "Vor dem Verkauf an Steuern denken: Gewinne können Abgeltungsteuer auslösen. Das "
                "Tool rechnet ohne Steuern. Wer neues Geld anlegt, kann damit zuerst die "
                "Untergewichte füllen und Verkäufe vermeiden."
            )
            st.download_button(
                "Auftragsliste als Datei speichern",
                trades.to_csv(index=False, sep=";", decimal=",", float_format="%.2f").encode(
                    "utf-8-sig"
                ),
                file_name=f"Auftragsliste_{rec.values['asof']}.csv",
                mime="text/csv",
            )
            label = (
                f"{len(done)} von {len(moves)} Aufträgen ausgeführt: Portfolio aktualisieren"
                if done
                else "Alles ausgeführt: Portfolio aktualisieren"
            )
            if st.button(
                label,
                help="Trägt die neuen Gewichte unter „Mein Portfolio“ ein und rechnet die Verkäufe "
                "auf die Grenze dieses Quartals an. Für einen Teil tippe zuerst die ausgeführten "
                "Aufträge an.",
            ):
                try:
                    confirm_plan(ctx, rec, plan, done or None)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    fresh_editor()
                    st.rerun()
        else:
            with st.expander("Vergleich Ist und Ziel"):
                show(trades, {f"Betrag {currency}": 0}, key="trades_table")
        section_flow(ctx, rec, variant, currency, plan.needed)
    # Eigener Zustand: Sonst klappt das Feld nach jeder Eingabe wieder zu.
    with st.expander(
        "Mein Portfolio",
        expanded=error is not None or not exists,
        key="portfolio_box",
        on_change="rerun",
    ):
        st.caption(
            stand_text(ctx)
            + f"Heutiger Wert je Klasse in {currency}, oder Prozentwerte, die zusammen 100 "
            "ergeben. "
            f"Wer einen Weltfonds hält, trägt ihn bei „{WORLD_NAME}“ ein"
            + (
                ". "
                if world_members(ctx.config)
                else ", die Zeilen der Regionen gelten für eigene Regionenfonds. "
            )
            + f"Gespeichert wird nur auf diesem Rechner (`{ctx.paths.portfolio.name}`)."
        )
        st.caption(
            "Einzelaktien und Aktienfonds gehören zu ihrer Region, offene Immobilienfonds zu "
            "„Immobilien“, Tages- und Festgeld zu „Cash“. Eigenheim, Firmenbeteiligungen und "
            "Versicherungen lässt du weg: Das Tool steuert nur den Teil, den du jederzeit "
            "umschichten kannst."
        )
        st.caption(
            "**Notreserve:** Ein paar Monatsausgaben auf dem Tagesgeld gehören nicht in die "
            "Anlage. Trag sie in der letzten Zeile ein oder lass sie weg; das Tool rührt sie nicht "
            "an. Was bei „Cash“ steht, kann es dagegen anlegen."
        )
        single = st.segmented_control(
            "Eingabe",
            [BY_CLASS, BY_FUND],
            default=BY_FUND if ctx.paths.positions.exists() else BY_CLASS,
            key=f"entry_mode_{st.session_state.get('portfolio_round', 0)}",
            help="Einzelne Fonds lohnen sich, wenn du mehrere je Klasse hältst. Das Programm "
            "addiert sie und merkt sich die Zuordnung.",
        )
        if single == BY_FUND:
            positions_editor(ctx, currency)
            return
        shown = frame.assign(Betrag=[ui.thousands(x, 2) if x else "" for x in frame["Betrag"]])
        edited = st.data_editor(
            shown,
            hide_index=True,
            disabled=["Klasse"],
            width="stretch",
            height=35 * len(frame) + 38,
            column_config={
                "Betrag": st.column_config.TextColumn(help="Zum Beispiel 50.000 oder 1.250,50")
            },
            key=f"portfolio_editor_{st.session_state.get('portfolio_round', 0)}",
        )
        amounts = None
        try:
            amounts = parse_amounts(edited["Betrag"])
        except ValueError as exc:
            st.error(str(exc))
        else:
            total = float(amounts.sum())
            unit = "% (als Prozentwerte)" if abs(total - 100) < 0.5 else currency
            kept = float(amounts.get(RESERVE, 0.0))
            rest = f", davon Notreserve {ui.thousands(kept, 2)}" if kept > 0 else ""
            st.markdown(f"**Summe: {ui.thousands(total, 2)} {unit}{rest}**")
            if unit == currency and 0 < total < 1000:
                st.warning("Die Summe ist sehr klein. Stimmen die Beträge?")
        flow_text = flow_since(ctx, currency)
        if st.button("Portfolio speichern", type="primary", disabled=amounts is None):
            try:
                save_portfolio(ctx, frame.assign(Betrag=amounts), parse_flow(flow_text))
            except ValueError as exc:
                st.error(str(exc))
            else:
                fresh_editor()
                st.rerun()


BY_CLASS, BY_FUND = "Summe je Klasse", "Einzelne Fonds"


def flow_since(ctx: Context, currency: str) -> str:
    """Fragt nach Zahlungen seit dem letzten Stand (E-210); leer beim ersten Mal."""
    if not (since := last_stand(ctx)):
        return ""
    return st.text_input(
        f"Seit dem {since} ein- oder ausgezahlt in {currency} (Auszahlung mit Minus)",
        placeholder="nichts, oder zum Beispiel 500 oder -2.000",
        key=f"flow_since_{st.session_state.get('portfolio_round', 0)}",
        help="Nur Geld, das von außen kam oder abgeflossen ist, auch in die Notreserve. "
        "Damit rechnet „Mein Verlauf“ deine Rendite ohne Zahlungen. Über „Ein- oder "
        "Auszahlung planen“ bestätigte Zahlungen sind schon gezählt.",
    )


def positions_editor(ctx: Context, currency: str) -> None:
    """Einzelne Fonds eintragen oder aus dem Depotauszug übernehmen (E-219)."""
    round_ = st.session_state.get("portfolio_round", 0)
    try:
        saved = read_positions(ctx.paths.positions, ctx.config)
    except PositionsError as exc:
        st.error(str(exc))
        saved = []
    upload = st.file_uploader(
        "Depotauszug einlesen (CSV oder Excel), freiwillig",
        type=["csv", "xlsx"],
        key=f"depot_upload_{round_}",
        help="Gebraucht werden Spalten für ISIN oder Name und für den Wert. Die Datei bleibt auf "
        "diesem Rechner.",
    )
    draft = saved
    notes: list[str] = []
    if upload is not None:
        try:
            draft, notes = read_depot(upload.name, upload.getvalue(), saved, ctx.config)
        except PositionsError as exc:
            st.error(f"Nicht übernommen. {exc}")
        else:
            unknown = sum(not p.asset for p in draft)
            st.success(
                f"{len(draft)} Zeilen gelesen, noch nicht gespeichert."
                + (f" Bei {unknown} fehlt die Klasse; bitte unten wählen." if unknown else "")
            )
            read = {p.isin or p.name for p in draft}
            rest = [p for p in saved if (p.isin or p.name) not in read]
            if any(p.value > 0 for p in rest):
                gone = ", ".join(sorted({p.name for p in rest if p.value > 0})[:5])
                if st.checkbox(
                    f"Fonds behalten, die nicht in der Datei stehen ({gone})",
                    value=True,
                    key=f"depot_keep_{round_}",
                    help="Zum Beispiel aus einem zweiten Depot, mit ihrem bisherigen Wert. "
                    "Nimm den Haken weg, wenn du sie verkauft hast.",
                ):
                    draft = [*draft, *rest]
    for note in notes:
        st.warning(note)
    st.caption(
        "Ein Mischfonds bekommt mehrere Zeilen mit derselben ISIN, je Klasse seinen Teilbetrag. "
        "Beim nächsten Einlesen verteilt das Programm seinen Wert im gleichen Verhältnis."
    )
    edited = st.data_editor(
        positions_table(draft, ctx.config),
        hide_index=True,
        width="stretch",
        num_rows="dynamic",
        column_config={
            "Name": st.column_config.TextColumn(width="medium"),
            "ISIN": st.column_config.TextColumn(width="small", help="Freiwillig"),
            "Klasse": st.column_config.SelectboxColumn(
                options=[OPEN, *class_names(ctx.config).values()], width="medium"
            ),
            "Wert": st.column_config.TextColumn(f"Wert {currency}", width="small"),
        },
        key=f"positions_editor_{round_}_{len(draft)}_{'' if upload is None else upload.file_id}",
    )
    entered, problem = [], ""
    try:
        entered = positions_from_table(edited, ctx.config)
    except PositionsError as exc:
        problem = str(exc)
    if problem:
        st.info(problem)
    else:
        st.markdown(f"**Summe: {ui.thousands(sum(p.value for p in entered), 2)} {currency}**")
    flow_text = flow_since(ctx, currency)
    if st.button("Fonds speichern", type="primary", disabled=bool(problem) or not entered):
        try:
            save_positions(ctx, entered, parse_flow(flow_text))
        except ValueError as exc:
            st.error(str(exc))
        else:
            fresh_editor()
            st.rerun()


def section_flow(ctx: Context, rec: View, variant: str, currency: str, due: bool) -> None:
    """Geplante Ein- oder Auszahlung: Was dafür kaufen oder verkaufen? (E-185)"""
    with st.expander("Ein- oder Auszahlung planen", key="flow_box", on_change="rerun"):
        st.caption(
            "Für neues Geld, eine Entnahme oder die Ausschüttung einer Stiftung. Eine Auszahlung "
            "kommt aus dem, was über dem Ziel liegt, eine Einzahlung geht in das, was darunter "
            "liegt; ausgeschlossene Anlagen und verletzte Quoten kommen zuerst. So brauchst du "
            "weniger Umschichtungen."
        )
        left, right = st.columns([1, 1.4], vertical_alignment="bottom")
        kind = left.segmented_control(
            "Richtung", ["Auszahlung", "Einzahlung"], default="Auszahlung", key="flow_kind"
        )
        typed = right.text_input(
            f"Betrag in {currency}",
            placeholder="zum Beispiel 10.000",
            key=f"flow_amount_{st.session_state.get('portfolio_round', 0)}",
        )
        if not typed.strip() or kind is None:
            return
        try:
            amount = float(parse_amounts(pd.Series([typed])).iloc[0])
            if amount <= 0:
                raise ValueError("Bitte einen Betrag über null eingeben.")
            amount = amount if kind == "Einzahlung" else -amount
            together = due and st.toggle(
                "Fällige Umschichtung in derselben Liste erledigen",
                key="flow_together",
                help="Zahlung und Umschichtung ergeben zusammen einen Auftrag je Fonds. Die "
                "Verkäufe der Umschichtung zählen auf die Grenze dieses Quartals.",
            )
            plan = plan_flow(ctx, rec, variant, amount, together)
        except ValueError as exc:
            st.error(str(exc))
            return
        st.html(ui.order_table(plan.table[plan.table["Aktion"] != "–"], currency))
        for text in plan.breaches:
            st.warning(f"Danach noch offen. {text}")
        for note in plan.notes:
            st.caption(note)
        st.caption(
            "„Danach“ und „Ziel“ beziehen sich auf das Vermögen nach der Zahlung. Bei Verkäufen "
            "können Steuern anfallen."
        )
        if st.button("Zahlung ausgeführt: Portfolio aktualisieren", key="flow_done"):
            confirm_flow(ctx, rec, plan, amount)
            fresh_editor()
            st.rerun()


def probability_chart(probs: pd.DataFrame) -> go.Figure:
    """Wahrscheinlichkeit je Umfeld und Methode; die Linie bei 25 % heißt: keine Sicht."""
    fig = go.Figure()
    for column, color in (("a", INK), ("b", "#8fa9c0")):
        if column in probs.columns:
            fig.add_trace(
                go.Bar(
                    y=probs.index,
                    x=probs[column],
                    orientation="h",
                    name=METHOD_NAMES[column],
                    marker={"color": color, "cornerradius": 4},
                    text=[f"{de(x, 0)} %" for x in probs[column]],
                    textposition="outside",
                    cliponaxis=False,
                    hovertemplate="%{y}: %{x:.0f} %<extra>" + METHOD_NAMES[column] + "</extra>",
                )
            )
    fig.add_vline(x=25, line={"color": ORANGE, "width": 1.5, "dash": "dot"})
    fig.add_annotation(
        x=25, y=1.0, yref="paper", yanchor="bottom", text="25 % = keine Sicht", showarrow=False
    )
    fig.update_layout(
        height=310,
        margin={"t": 34, "l": 10, "r": 40, "b": 10},
        bargap=0.35,
        bargroupgap=0.12,
        yaxis={"autorange": "reversed"},
        xaxis={"visible": False, "range": [0, 108]},
        legend={"orientation": "h", "y": -0.05, "traceorder": "normal"},
    )
    return fig


def page_title(title: str, lead: str) -> None:
    """Überschrift einer Seite mit einem erklärenden Satz."""
    st.header(title)
    st.html(f'<p class="nv-lead">{escape(ui.nbsp(lead))}</p>')


def page_regime(ctx: Context, rec: View | None, variant: str) -> None:
    page_title(
        "Wirtschaftliches Umfeld",
        "Vier Umfelder, je nachdem ob Wachstum und Inflation steigen oder fallen. Methode A liest "
        "Makrodaten aus den USA und der Eurozone, Methode B ist ein Statistikmodell für die USA.",
    )
    if rec is not None:
        st.write(str(rec.values["situations"][variant]))
        probs = rec.tables["probs"].assign(
            a=variant_probabilities(rec, variant if "@" in variant else "ab")
        )
        ui.chart(probability_chart(probs * 100))
        st.caption(strength_text(rec, variant))
    a, b = regime_history(ctx)
    if a is None or b is None:
        st.info("Noch keine Regime-Historie. Bitte links auf „Neue Daten laden“ klicken.")
        return
    st.markdown("### Verlauf")
    ui.chart(regime_bands(a["regime"], METHOD_NAMES["a"]))
    ui.chart(regime_bands(b[("B", "regime")], METHOD_NAMES["b"]))
    sure = b[[("B", f"{q}") for q in QUADRANTS]].dropna(how="all").max(axis=1)
    if len(sure):
        st.caption(
            f"In {pct(float((sure > 0.9).mean()), 0)} der Monate lag die Wahrscheinlichkeit der "
            "Methode B für ein einziges Umfeld über 90 %. Das zeigt, wie das Modell rechnet, und "
            "nicht, wie oft es recht hat."
        )
    rate, table = agreement(b)
    st.metric("Übereinstimmung von A und B über die Historie", pct(rate, 0))
    if ("vergleich", "begruendung") in b.columns:
        last = b[("vergleich", "begruendung")].dropna()
        if not last.empty:
            st.markdown("**Worauf sich die Methoden stützen**")
            st.write(str(last.iloc[-1]))
    if ("GMM", "regime") in b.columns:
        other = b[("GMM", "regime")].dropna()
        mine = b[("B", "regime")].dropna()
        if not other.empty and not mine.empty:
            same = other.iloc[-1] == mine.iloc[-1]
            st.markdown("**Gegenprobe zu Methode B**")
            st.write(
                f"Ein einfacheres Modell ohne Gedächtnis sieht {LABELS[other.iloc[-1]]}, "
                + (
                    "also dasselbe wie Methode B."
                    if same
                    else f"Methode B dagegen {LABELS[mine.iloc[-1]]}. Die Aussage von B ist "
                    "zurzeit also unsicher."
                )
            )
    with st.expander("Kreuztabelle (Zeilen: A, Spalten: B, Anzahl Monate)"):
        show(table.rename(index=LABELS, columns=LABELS), 0, index=True)
    report = ctx.markdown("regime_b_latest.md")
    if report:
        with st.expander("Bericht Methode B und Vergleich"):
            st.markdown(report)


def debt_measured(ctx: Context) -> bool:
    """Gibt es zum jüngsten Stichtag wenigstens einen gemessenen Schuldenstress-Score?"""
    debt = ctx.csv("debt_history.csv", parse_dates=["date"])
    return debt is not None and bool(latest_debt(debt)["score"].notna().any())


def page_debt(ctx: Context) -> None:
    page_title(
        "Schuldenzyklus",
        "Wie angespannt die Staats- und Privatschulden eines Landes im langen Vergleich sind. "
        "In der Hauptempfehlung ist das nicht enthalten; einbeziehen lässt es sich in den "
        "Experteneinstellungen.",
    )
    debt = ctx.csv("debt_history.csv", parse_dates=["date"])
    if debt is None:
        st.info("Noch kein Schuldenzyklus. Bitte links auf „Neue Daten laden“ klicken.")
        return
    countries = [str(c) for c in sorted(debt["country"].unique())]
    picked = st.multiselect(
        "Länder im Diagramm",
        countries,
        default=[c for c in ("US", "DE", "JP") if c in countries],
        format_func=lambda c: COUNTRIES.get(c, c),
        select_all=False,
        key="debt_countries",
    )
    fig = go.Figure()
    for color, country in zip(SERIES_COLORS, countries, strict=False):
        if country not in picked:
            continue
        frame = debt[debt["country"] == country]
        fig.add_trace(
            go.Scatter(
                x=frame["date"],
                y=frame["score"],
                name=COUNTRIES.get(country, country),
                mode="lines",
                line={"width": 2, "color": color},
            )
        )
    fig.update_layout(
        height=340,
        title="Schuldenstress (0 = entspannt, 100 = kritisch)",
        margin={"t": 40},
        hovermode="x unified",
    )
    ui.chart(fig)
    if not debt_measured(ctx):
        st.warning(
            "Für kein Land liegen aktuelle Messwerte vor; die Datenquelle war beim letzten Lauf "
            "nicht erreichbar. Die Hauptempfehlung ist davon nicht betroffen."
        )
    last = shown_phases(debt, ctx.config)
    score = ctx.config.debt_cycle.score
    total = sum(c.enabled for c in score.components.values())
    rows, counter = [], []
    days = [str(e["date"]) for e in ctx.config.debt_cycle.assessments.values() if e.get("date")]
    assessed = f"{pd.Timestamp(max(days)):%d.%m.%Y}" if days else "unbekannt"
    for country in ctx.config.debt_cycle.score.countries:
        entry = ctx.config.debt_cycle.assessments.get(country, {})
        if entry.get("counter_position"):
            name = COUNTRIES.get(country, country)
            counter.append(
                f"**Was gegen die Einschätzung für {name} spricht:** {entry['counter_position']}"
            )
        rows.append(
            {
                "Land": COUNTRIES.get(country, country),
                "Gemessen": f"{last['components'].get(country, 0)} von {total}",
                "Score": last["score"].get(country),
                "Phase, gemessen": last["phase"].get(country, "–"),
                f"Einschätzung nach Dalio (Stand {assessed})": entry.get("phase") or "–",
            }
        )
    show(pd.DataFrame(rows))
    st.caption(
        "„Gemessen“ zählt die verfügbaren Bestandteile, zum Beispiel Schuldenstand, Zinslast oder "
        f"Kreditlücke. Unter {score.min_components_phase} von {total} nennt das Tool keine Phase. "
        "Schuldenstände erscheinen mit ein bis zwei Jahren Verzögerung."
    )
    for text in counter:
        st.write(text)
    report = ctx.markdown("debt_latest.md")
    if report and "## Warnungen" in report:
        warn = report.split("## Warnungen", 1)[1].split("## ", 1)[0]
        st.warning(warn.strip())


def base_steps(ctx: Context, rec: View, asset: str) -> str:
    """Woher das Basisgewicht kommt: Risikoparität, Umsetzung und Profil mit Zahlen (E-150)."""
    core = (
        "So viel, dass alle vier Umfelder etwa gleich viel Risiko beitragen. Ruhige Anlagen "
        "bekommen deshalb mehr Geld, schwankende weniger."
    )
    base = ctx.config.base
    stages = rec.tables.get("stages")
    profile = base.chosen_profile
    if stages is None or asset not in stages.index or rec.values.get("scenario"):
        return core
    row = stages.loc[asset]
    if stages["Risikoparität"].sub(stages["Quoten"]).abs().max() < 5e-5:
        return core
    parts = [f"Risikoparität über vier Umfelder: {pct(float(row['Risikoparität']))}"]
    if stages["Profil"].sub(stages["Risikoparität"]).abs().max() >= 5e-5:
        reasons = []
        if base.equity_split != "risiko":
            stock = ctx.config.universe.assets[asset].group == "Aktien"
            reasons.append("Aktien nach Marktgröße" if stock else "ohne Änderung")
        if profile.equity or profile.cash:
            reasons.append(f"Profil {profile.label}: {profile.text}")
        parts.append(f"dann {' und '.join(reasons)}: {pct(float(row['Profil']))}")
    if stages["Umsetzung"].sub(stages["Profil"]).abs().max() >= 5e-5:
        parts.append(f"nach dem Zusammenlegen: {pct(float(row['Umsetzung']))}")
    if stages["Quoten"].sub(stages["Umsetzung"]).abs().max() >= 5e-5:
        parts.append(f"nach deinen Quoten: {pct(float(row['Quoten']))}")
    return "; ".join(p for p in parts if not p.startswith("dann ohne Änderung:")) + "."


def derivation_steps(
    d: Derivation, variant: str, base_text: str, quotas: bool = False
) -> list[tuple[str, str]]:
    """Rechenweg in Worten mit den Zahlen der gewählten Klasse."""
    out = [
        (
            f"Basis: {pct(d.base)}",
            base_text,
        ),
        (
            f"Signal: {de(d.signal, 2, True)}",
            "Je Umfeld: Abstand der Wahrscheinlichkeit zu 25 % mal Annahme, dann die Summe. Über "
            "null spricht das Umfeld für die Klasse, unter null dagegen.",
        ),
        (
            f"Anpassung vor dem Ausgleich: {pp(d.raw, 2)}",
            f"Signal geteilt durch 2, mal Grenze der Klasse ({de(d.limit * 100, 0)} Pp.), mal "
            f"Stärke ({pct(d.strength, 0)})"
            + (f", mal {de(d.scale, 0)} (gewählter Makro-Einfluss)" if d.scale != 1 else "")
            + ".",
        ),
        (
            f"Anpassung nach dem Ausgleich: {pp(d.tilt, 2)}",
            "Käufe und Verkäufe müssen sich aufheben. Die größere Seite wird gekürzt; keine "
            "Klasse fällt unter null, und das Zusatzrisiko bleibt begrenzt."
            + (" Auch deine Quoten können sie kürzen." if quotas else ""),
        ),
    ]
    if variant.endswith("+overlay"):
        out.append((f"Schuldenzyklus: {pp(d.overlay, 2)}", "Manuelle Einschätzung je Land."))
    out.append((f"Zielgewicht: {pct(d.target)}", "Basis plus Anpassung."))
    return out


def base_notes(ctx: Context, rec: View) -> None:
    """Erklärt auffällige Gewichte der Basis (E-126)."""
    base = rec.tables["targets"]["base"].fillna(0.0)
    names = {k: a.name for k, a in ctx.config.universe.assets.items()}
    twice = [
        a
        for a in base.index
        if sum(a in members for members in ctx.config.base.baskets.values()) > 1
    ]
    top = [a for a in sorted(twice, key=lambda a: -float(base[a])) if float(base[a]) > 5e-5]
    chosen, split = ctx.config.base.chosen_profile, ctx.config.base.equity_split
    changes = ""
    if split == "risiko" and not chosen.equity:
        changes += (
            "- **Kleine Positionen:** Aktien USA, Europa und Japan teilen sich mit Anleihen und "
            "Immobilien ein einziges Umfeld; jede einzelne ist deshalb klein.\n"
        )
    if chosen.equity or chosen.cash:
        changes += (
            f"- **Dein Profil {chosen.label}:** {chosen.text}. Die Beimischung verschiebt alle "
            "Gewichte; die vier Umfelder tragen dann nicht mehr gleich viel zum Risiko bei.\n"
        )
    if split != "risiko":
        changes += (
            "- **Deine Umsetzung:** Aktien sind nach Marktgröße verteilt"
            + ("." if split == "markt" else ", kleinere Anlagen in verwandten zusammengelegt.")
            + "\n"
        )
    changes += (
        "- **Ändern:** Unter „Mein Profil“ lassen sich Umsetzung, Ausschlüsse und Aktienanteil "
        "festlegen."
    )
    (now, sharpe), (half, sharpe_half) = REFERENCE_DOUBLES
    doubles = (
        f" Mit halbem Gewicht je Umfeld wäre das Ergebnis seit 2008 ähnlich gewesen: {pct(half)} "
        f"statt {pct(now)} Rendite pro Jahr, Sharpe Ratio {de(sharpe_half, 2)} statt "
        f"{de(sharpe, 2)} (Referenzlauf vom {REFERENCE_DATE})."
    )
    with st.expander("Warum sieht die Basis so aus? Auffällige Gewichte"):
        st.write(
            "Die Basis fragt nicht, wie groß ein Markt ist, sondern in welchem Umfeld eine Anlage "
            "hilft und wie stark sie schwankt. Deshalb weicht sie deutlich von einem üblichen "
            "Weltportfolio ab. Das ist eine bewusste Annahme und kein Beleg, dass diese Anlagen "
            "besser sind."
        )
        st.markdown(
            "- **Doppelt eingeplant:** Diese Anlagen helfen in zwei Umfeldern und bekommen deshalb "
            "zwei Risikoanteile, nach demselben Grundsatz wie im Vorbild von Bridgewater, das zum "
            "Beispiel Rohstoffe zwei Umfeldern zuordnet: "
            + ", ".join(f"{names[a]} ({pct(float(base[a]))})" for a in top)
            + "."
            + doubles
            + "\n"
            "- **Allein in ihrer Rolle:** Kurze Staatsanleihen schwanken kaum. Damit sie "
            "gleich viel zum Risiko beitragen, brauchen sie viel Geld.\n" + changes
        )


def waterfall_range(row: pd.Series) -> list[float]:
    """Achse mit mindestens ±0,5 Prozentpunkten, damit fast nichts auch klein aussieht."""
    points = np.cumsum([float(row["Overlay"]), *(float(row[q]) for q in QUADRANTS)])
    low, high = min(0.0, float(points.min())), max(0.0, float(points.max()))
    room = 0.25 * max(high - low, 0.5)
    return [min(low - room, -0.5), max(high + room, 0.5)]


def waterfall(row: pd.Series, name: str, variant: str) -> go.Figure:
    """Beiträge der Umfelder zur Abweichung einer Klasse."""
    steps = {"Schuldenzyklus": float(row["Overlay"])} if variant.endswith("+overlay") else {}
    steps |= {SHORT[q]: float(row[q]) for q in QUADRANTS}
    total = float(row["Ziel"] - row["Basis"])
    fig = go.Figure(
        go.Waterfall(
            x=[*steps, "Abweichung<br>gesamt"],
            measure=["relative"] * len(steps) + ["total"],
            y=[*steps.values(), 0],
            text=[de(x, 2, True) for x in [*steps.values(), total]],
            textposition="outside",
            cliponaxis=False,
            increasing={"marker": {"color": BLUE}},
            decreasing={"marker": {"color": ORANGE}},
            totals={"marker": {"color": GREY}},
            connector={"line": {"width": 1, "color": "#c2c2c2"}},
        )
    )
    fig.update_layout(
        height=430,
        title=f"{name}<br>Beitrag je Umfeld in Prozentpunkten",
        margin={"t": 60, "l": 10, "r": 10},
        yaxis={"showticklabels": False, "zeroline": True, "range": waterfall_range(row)},
    )
    return fig


def page_derivation(ctx: Context, rec: View | None, variant: str) -> None:
    if rec is None:
        return
    v = rec.values
    page_title(
        "Wie die Gewichte entstehen",
        "Jedes Zielgewicht ist die Basis plus eine Anpassung an das Umfeld. Wähle eine Klasse, um "
        "den Rechenweg mit den aktuellen Zahlen zu sehen.",
    )
    if v.get("scenario"):
        st.warning(f"SZENARIO (nicht die Konfiguration): {v['scenario']}")
    detail = rec.tables[f"detail:{variant}"]
    parts = rec.tables[f"parts:{variant}"]
    names = detail["Klasse"].to_dict()
    order = parts["Ziel"].sort_values(ascending=False).index
    largest = str((parts["Ziel"] - parts["Basis"]).abs().idxmax())
    asset = st.selectbox(
        "Klasse",
        list(order),
        index=list(order).index(largest),
        format_func=lambda a: names[a],
        width=440,
    )
    d = derivation(rec, ctx.config, variant, str(asset))
    left, right = st.columns([1, 1], gap="large")
    with left:
        ui.steps(
            derivation_steps(
                d, variant, base_steps(ctx, rec, str(asset)), bool(ctx.config.base.quotas)
            )
        )
    with right:
        ui.chart(waterfall(parts.loc[asset] * 100, names[asset], variant))
    st.markdown("**Schritt 2 im Einzelnen: vom Umfeld zum Signal**")
    show(d.table, {"Wahrscheinlichkeit %": 0, "Annahme": 0, "Beitrag zum Signal": 2})
    st.caption(
        "Annahme: −2 = das Umfeld schadet der Klasse stark, 0 = kein Einfluss, +2 = es hilft ihr "
        "stark. Die Annahmen stehen fest und werden nicht an die Vergangenheit angepasst."
    )
    if text := str(v.get("assumption_text") or ""):
        st.info("**Wie gut trafen die Annahmen zu?** " + text)
    base_notes(ctx, rec)
    st.markdown("### Alle Klassen im Überblick (Prozentpunkte)")
    full = parts.loc[order].rename(columns={**QUADRANT_LABELS, "Overlay": "Schuldenzyklus"}) * 100
    full = full.rename(columns={"Regime": "Abweichung"} | SHORT_WORDS)
    front = ["Basis", "Ziel", "Abweichung"]
    full = full[[*front, *[c for c in full.columns if c not in front]]]
    if not variant.endswith("+overlay"):
        full = full.drop(columns=["Schuldenzyklus"])
    full.insert(0, "Klasse", [names[a].split(" (TIPS")[0] for a in order])
    show(full, 2, key="parts_table")
    if world_members(ctx.config):
        st.caption("Die Aktienregionen stecken alle in deinem Weltfonds; gekauft wird nur dieser.")
    ui.facts(
        {
            "Geschätzte Schwankung pro Jahr": pct(v["volatility"][variant]),
            "Tracking Error zur Basis": pct(v["tracking_error"][variant], 2),
            "Anders verteilt als die Basis": pct(v["active_share"][variant]),
        }
    )
    targets = rec.tables["targets"].loc[order] * 100
    targets = targets[["base", *[c for c in targets.columns if c != "base"]]]
    targets = targets.rename(columns=lambda c: "Basis" if c == "base" else variant_label(str(c)))
    targets.insert(0, "Klasse", [names[a] for a in order])
    with st.expander("Alle Varianten (Zielgewichte in %)"):
        show(targets, key="variants_table")
    if "optimizer" in rec.tables:
        with st.expander("Gegenprobe mit einem Optimierer (ohne Einfluss auf die Empfehlung)"):
            check = rec.tables["optimizer"].reindex(order) * 100
            check.insert(0, "Klasse", [names[a] for a in order])
            st.caption(
                "„von/bis“ sind das 5. und 95. Perzentil aus Zufallswiederholungen. Der Wert des "
                "Optimierers selbst kann außerhalb liegen; das zeigt, wie unzuverlässig er ist."
            )
            show(check)
    st.markdown(f"### Währungen ({v['base_currency']})")
    st.write(
        "Ungesicherter Anteil: "
        + exposure_text(v["exposure"])
        + f" · Anteil der Wechselkurse am Risiko: {pct(v['currency_risk'])}"
    )
    st.caption(CURRENCY_NOTE)
    currency = rec.tables["currency"].copy()
    currency.insert(0, "Klasse", [names.get(str(a), str(a)) for a in currency.index])
    show(currency)


def level_display(table: pd.DataFrame) -> pd.DataFrame:
    """Stufenvergleich mit Prozentspalten."""
    ratios = ("Sharpe", "Information Ratio", "p-Wert")
    out = table.copy()
    for column in out.columns:
        if not str(column).startswith(ratios):
            out[column] = out[column] * 100
    hidden = ("Information Ratio", "Sharpe", "Tracking Error")  # stehen im Bericht
    out = out.drop(columns=[c for c in out.columns if str(c).startswith(hidden)])
    return out.rename(columns=lambda c: c if str(c).startswith(ratios) else f"{c} %")


BITCOIN_NOTE = (
    "Bitcoin ist im Rückblick stark gestiegen, und dass es zur Auswahl gehört, wissen wir "
    "erst heute. Realistischer ist deshalb der Blick auf die Zeile „Basis ohne Bitcoin“."
)


def bitcoin_text(ctx: Context) -> str:
    """Wirkung von Bitcoin aus demselben Backtest, der in der Tabelle steht."""
    own = ctx.view("backtest")
    with_it, without, whose = *REFERENCE_BITCOIN, " beim Profil Ausgeglichen"
    if own is not None and own.current:
        summary = own.tables["metrics_test"]
        if BASE_NO_BITCOIN not in summary.index:
            return ""
        with_it = float(summary.loc[BASE, "Rendite p. a."])
        without = float(summary.loc[BASE_NO_BITCOIN, "Rendite p. a."])
        whose = ""
    return (
        f"Die Rendite seit 2008 enthält Bitcoin; ohne Bitcoin waren es{whose} {pct(without)} statt "
        f"{pct(with_it)}. "
    )


def reference_backtest(ctx: Context, variant: str) -> None:
    """Mitgelieferter Lauf mit echten Daten, solange kein eigener Backtest vorliegt."""
    st.markdown("### Das Wichtigste seit 2008")
    ui.comparison(
        [
            (name, pct(growth), pct(loss), pct(vol))
            for name, (growth, loss, vol) in REFERENCE_BACKTEST.items()
        ],
        ("Rendite pro Jahr", "Größter Rückgang", "Schwankung"),
    )
    st.write(evidence_text(None, ctx.config, variant))
    st.caption(
        f"Mitgelieferter Lauf mit echten Daten vom {REFERENCE_DATE} für das Profil Ausgeglichen in "
        "Euro. Einen eigenen Backtest mit deinem Profil kannst du unten starten."
    )
    st.info(BITCOIN_NOTE)
    if hint := tested_with(None, ctx.config):
        st.warning(hint)
    report = resources.files("navigator.dashboard").joinpath("assets/referenz_backtest.md")
    if report.is_file():
        with st.expander("Vollständiger Bericht zu diesem Lauf"):
            st.markdown(report.read_text(encoding="utf-8"))


def page_backtest(ctx: Context, variant: str) -> None:
    page_title(
        "Backtest",
        "Was die Methode in der Vergangenheit gebracht hätte: Monat für Monat gerechnet, nach "
        "Kosten. Jede Entscheidung nutzt nur, was damals bekannt war, mit drei Ausnahmen: Einige "
        "Reihen gibt es nur in später korrigierter Fassung; wo eine Ersatzreihe an einen Fonds "
        "anschließt, stammt der Abgleich aus dessen ersten drei Jahren; und die damaligen "
        "Marktgewichte der Aktienregionen sind aus wenigen Stützjahren geschätzt.",
    )
    bt = ctx.view("backtest")
    if bt is None:
        reference_backtest(ctx, variant)
        if ctx.view("recommend") is not None:
            start_button(ctx, "backtest", BACKTEST, "run_backtest")
        return
    if not bt.current:
        st.warning(OUTDATED.format(BACKTEST))
        start_button(ctx, "backtest", BACKTEST, "run_backtest")
        return
    returns = bt.tables["returns"]
    returns.index = pd.to_datetime(returns.index)
    names = list(returns.columns)
    level = split_level(variant.partition("+")[0])[1]
    own = f"Einfluss: {levels(ctx.config)[level].label}" if level else MAIN
    default = [n for n in (BASE, own, "60/40 (EUR)") if n in names]
    listed = [n for n in (BASE, BASE_NO_BITCOIN, own, "60/40 (EUR)") if n in names]
    summary = bt.tables["metrics_test"]
    st.markdown("### Das Wichtigste seit 2008")
    ui.comparison(
        [
            (
                {MAIN: "Mit Makro-Anpassung (Zurückhaltend)", own: "Mit Makro-Anpassung"}.get(n, n)
                if n != BASE
                else "Basis ohne Anpassung",
                pct(summary.loc[n, "Rendite p. a."]),
                pct(summary.loc[n, "Max. Drawdown"]),
                pct(summary.loc[n, "Volatilität"]),
            )
            for n in listed
            if n in summary.index
        ],
        ("Rendite pro Jahr", "Größter Rückgang", "Schwankung"),
    )
    st.write(evidence_text(bt, ctx.config, variant))
    if BASE_NO_BITCOIN in summary.index:
        st.info(BITCOIN_NOTE)
    if hint := tested_with(bt, ctx.config):
        st.warning(hint)
        start_button(ctx, "backtest", BACKTEST, "run_backtest_again")
    st.caption(
        "Nicht perfekt: Daten der Eurozone und der OECD-Frühindikator liegen nur im heutigen, "
        "nachträglich korrigierten Stand vor. US-Daten gibt es in damaliger Fassung erst ab dem "
        "Beginn der gespeicherten Datenstände; davor zählt der erste gespeicherte Stand. "
        "Gold beruht bis 2004 auf Monatsdurchschnitten, "
        "Trendfolge bis 2019 auf "
        "einer Ersatzreihe. Einzelheiten stehen im Backtest-Bericht."
    )
    chosen = st.multiselect("Strategien im Diagramm", names, default=default)
    fig = go.Figure()
    for name in chosen:
        fig.add_trace(
            go.Scatter(
                x=returns.index,
                y=(1 + returns[name].fillna(0)).cumprod(),
                name=name,
                opacity=0.55 if name == BASE else 1.0,  # liegt oft unter der Variante
                line={
                    "width": 5 if name == BASE else 2,
                    "color": strategy_color(name, names),
                },
            )
        )
    fig.update_layout(
        height=420,
        yaxis={
            "type": "log",
            "tickvals": [0.5, 1, 2, 5, 10, 20, 50, 100, 200],
            "ticktext": ["0,5", "1", "2", "5", "10", "20", "50", "100", "200"],
        },
        title="Wertentwicklung von 1 (logarithmische Skala, nach Kosten)",
        margin={"t": 40},
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.15},
    )
    ui.chart(fig)
    regimes = bt.tables["regimes"]["regime"]
    regimes.index = pd.to_datetime(regimes.index)
    ui.chart(regime_bands(regimes[regimes.index >= returns.index.min()], "Umfeld nach Methode A"))
    st.markdown("### Einzelheiten für Fachleute")
    for title, key in (
        ("Prüfzeitraum ab 2008", "metrics_test"),
        ("Entwicklung bis 2007 (teils synthetische Daten)", "metrics_dev"),
        ("Gesamt (Näherung, bis 2019 teils Ersatzreihen)", "metrics_all"),
    ):
        with st.expander(f"Kennzahlen: {title}"):
            show(metrics_display(bt.tables[key]), index=True)
    st.caption(
        "„Mehrrendite risikogleich“ ist der Vorsprung bei gleicher Volatilität wie die Basis. "
        "* = nicht umsetzbar."
    )
    v = bt.values
    placebo = bt.tables["placebo"]
    if not placebo.empty:
        box = st.expander("Zufallstest")
        reference = float(v["reference"]["IR"])
        hist = go.Figure(go.Histogram(x=placebo["IR"], nbinsx=40, marker_color=BLUE))
        hist.add_vline(
            x=reference, line_color=ORANGE, line_width=2, annotation_text="echte Strategie"
        )
        hist.update_layout(
            height=300,
            title=f"Zufallstest der Stufe Zurückhaltend: Information Ratio bei zufälligem Timing "
            f"(p-Wert {de(v['placebo_p'], 3)})",
            margin={"t": 40},
            bargap=0.05,
        )
        with box:
            ui.chart(hist)
    with st.expander("Deflated Sharpe Ratio"):
        st.write(f"{de(v['deflated'], 3)} bei {v['n_trials']} Varianten.")
        st.caption(
            "Prüft nur, ob die Strategie eine Überrendite gegenüber Cash hatte, nicht ob sie "
            "besser als die Basis war. Dafür steht der Zufallstest."
        )
    level_tests, influence = bt.tables.get("levels"), bt.tables.get("influence")
    if level_tests is not None and not level_tests.empty:
        st.markdown("### Makro-Einfluss: Stufen im Vergleich")
        st.write(
            "„Abweichung Ø“ vergleicht die Ziele mit der Basis, „gehalten Ø“ die Bestände: Unter 2 "
            "Prozentpunkten wird nicht gehandelt. Der p-Wert vergleicht "
            "jede Stufe mit zufälligem Timing; belegt wäre ein Vorteil unter 0,05."
        )
        show(level_display(level_tests), {"p-Wert": 2}, True)
    if influence is not None and not influence.empty:
        with st.expander("Wo der Makro-Einfluss verloren geht (umgeschichteter Anteil)"):
            show(influence, 1, index=True)
    with st.expander("Sensitivität (Parameter ±50 %)"):
        show(metrics_display(bt.tables["sensitivity"]))
    if report := ctx.markdown("backtest_latest.md"):
        with st.expander("Vollständiger Backtest-Bericht"):
            st.markdown(report)


def page_data(ctx: Context, rec: View | None) -> None:
    from navigator.data.providers.private_infra import PrivateInfraStore

    page_title("Daten und Qualität", "Herkunft, Alter und Prüfung aller verwendeten Reihen.")
    st.info(
        "Nutzungsrechte: Mehrere Quellen (unter anderem Yahoo Finance, Tiingo und einzelne Reihen "
        "bei FRED) sind nur für die private, nicht gewerbliche Nutzung frei. Family Offices "
        "und Stiftungen brauchen dafür eigene Rechte oder eigene Kursdateien (siehe unten). Es "
        "werden nur Daten auf diesem Rechner gespeichert."
    )
    report = ctx.markdown("validation_latest.md")
    if report:
        head, *sections = report.split("\n## ")
        counts = re.search(r"\*\*(\d+) Fehler, (\d+) Warnungen", head)
        errors = int(counts.group(1)) if counts else 0
        st.markdown("### Für dich wichtig")
        notes = [] if rec is None else [str(x) for x in rec.values["notes"]]
        if errors:
            st.error(
                f"{errors} Fehler in den Daten. Einzelheiten stehen unten unter „Befunde“; bitte "
                "vorher nicht handeln."
            )
        elif notes:
            st.warning(" ".join(notes))
        elif open_suspicious(ctx.config, ctx.paths):
            pass  # die Meldung folgt gleich
        elif rec is not None:
            st.success(
                "Für das gespeicherte Ergebnis zum "
                f"{pd.Timestamp(str(rec.values['asof'])):%d.%m.%Y} waren alle Daten vorhanden und "
                "aktuell."
            )
        suspicious_prices(ctx)
        own_files(ctx)
        commercial_use(ctx)
        st.markdown("### Technische Prüfung")
        st.caption(
            "Für Fachleute. Die meisten Warnungen betreffen Unterschiede zwischen zwei Quellen, "
            "frühere Ersatzreihen oder den Schuldenzyklus. Meist sind die Unterschiede klein. "
            "Einzelne Monate weichen deutlich ab, vermutlich weil in der Zweitquelle "
            "Ausschüttungen fehlen. Es gilt immer die zuerst genannte Quelle; "
            "Einzelheiten stehen unter „Zweitquelle im Detail“."
        )
        st.markdown(head.split("\n", 1)[-1])
        for section in sections:
            title, _, body = section.partition("\n")
            with st.expander(title):
                st.markdown(body)
    else:
        st.info("Noch kein Prüfbericht. Bitte links auf „Neue Daten laden“ klicken.")
        own_files(ctx)
        commercial_use(ctx)
    store = PrivateInfraStore(ctx.paths.processed / "private_infra.json")
    pending = [v for v in store.load() if v.status == "pending"]
    st.markdown("**Private Infrastruktur: neu importierte Werte**")
    if not pending:
        st.write("Keine offenen Werte.")
    for value in pending:
        cols = st.columns([4, 1, 1])
        cols[0].write(
            f"{value.series} {value.period}: {value.value} {value.unit} ({value.source_url})"
        )
        if cols[1].button("Bestätigen", key=f"ok-{value.id}"):
            store.set_status(value.id, "confirmed")
            st.rerun()
        if cols[2].button("Verwerfen", key=f"no-{value.id}"):
            store.set_status(value.id, "rejected")
            st.rerun()


def commercial_use(ctx: Context) -> None:
    """Gewerbliche Nutzung: private Quellen aus, Liste der fehlenden Kurse, Vorlage (E-144)."""
    with st.expander(
        "Gewerbliche Nutzung (Family Office, Stiftung, Beratung)",
        expanded=read_commercial(ctx.paths),
        key="commercial_box",
        on_change="rerun",
    ):
        st.write(
            "Yahoo Finance, Tiingo, Coin Metrics und AQR erlauben nur private oder nicht "
            "gewerbliche Nutzung. Mit diesem Schalter ruft das Tool sie nicht mehr ab. Alle Kurse "
            "kommen dann aus deinen Dateien, zum Beispiel aus einem lizenzierten Datendienst. "
            "Einzelne Reihen bei FRED gehören Dritten; prüfe deren Bedingungen selbst."
        )
        now = read_commercial(ctx.paths)
        wanted = st.toggle("Gewerbliche Nutzung", value=now, key="commercial_toggle")
        if wanted != now:
            save_commercial(ctx.paths, wanted)
            st.session_state["commercial_note"] = (
                "Eingeschaltet: Private Quellen werden nicht mehr abgerufen."
                if wanted
                else "Ausgeschaltet: Das Tool nutzt wieder alle Quellen."
            )
            st.rerun()
        if note := st.session_state.pop("commercial_note", None):
            st.success(note)
        if now and (stored := private_files(ctx)):
            st.warning(
                "Von früher liegen noch Kurse aus Quellen nur für private Nutzung auf diesem "
                "Rechner. Gerechnet wird damit nicht mehr."
            )
            if st.button(f"Private Kurse löschen ({len(stored)} Dateien)", key="private_delete"):
                delete_private_files(ctx)
                st.session_state["commercial_note"] = "Private Kurse sind gelöscht."
                st.rerun()
        st.markdown("**Kurse übernehmen**")
        upload = st.file_uploader(
            "Datei mit allen Klassen (CSV oder Excel)",
            type=["csv", "xlsx"],
            key="own_upload",
            help="Eine Spalte je Klasse oder eine Zeile je Kurs mit Datum, ISIN, Kurs und Währung.",
        )
        if upload is not None and st.button("Datei prüfen und übernehmen", type="primary"):
            try:
                found, notes = save_upload(
                    ctx.config, ctx.paths.static, upload.name, upload.getvalue()
                )
            except OwnFileError as exc:
                st.error(f"Nicht übernommen. {exc}")
            else:
                st.success(f"Übernommen: {len(found)} Reihen ({', '.join(found)}).")
                if notes:
                    st.warning("Bitte prüfen:\n\n" + "\n".join(f"- {x}." for x in notes))
        daily = st.file_uploader(
            "S&P 500, Tageswerte (CSV)",
            type=["csv"],
            key="equity_upload",
            help="Erste Zeile „Datum;USD“, danach je Handelstag Datum und Indexstand. Methode B "
            "leitet daraus Trend und Schwankung ab.",
        )
        if daily is not None and st.button("Tageswerte prüfen und übernehmen", type="primary"):
            try:
                st.success(save_daily(ctx.config, ctx.paths.static, daily.getvalue()))
            except OwnFileError as exc:
                st.error(f"Nicht übernommen. {exc}")
        last = month_end(None)
        st.download_button(
            "Vorlage für alle Klassen (alle.csv)",
            template(ctx.config, last).encode("utf-8-sig"),
            file_name="alle.csv",
            mime="text/csv",
        )
        st.caption(
            "Gebraucht werden Monatsendstände des Gesamtertragsindex. Als Überschrift geht auch "
            "der "
            "Klassenname oder die ISIN des Beispielfonds, jeweils mit Währung. "
            "Nur der S&P 500 braucht Tageswerte und deshalb das zweite Feld. Abgelegt wird alles "
            f"unter `{ctx.paths.static / FOLDER}`."
        )
        if not now:
            return
        try:
            absent = missing_own(ctx.config, ctx.paths.static)
        except OwnFileError as exc:
            st.error(str(exc))
            return
        if absent:
            names = {k: a.name for k, a in ctx.config.universe.assets.items()}
            names[US_EQUITY] = "S&P 500, Tageswerte"
            st.warning(
                (
                    "Es fehlt noch eine Reihe: "
                    if len(absent) == 1
                    else f"Es fehlen noch {len(absent)} Reihen: "
                )
                + ", ".join(f"{names.get(n, n)} (`{n}`)" for n in absent)
                + ". Vorher ist keine neue Empfehlung möglich. Ausgeschlossene Klassen brauchen "
                "keine Datei."
            )
        else:
            st.success("Alle nötigen Kurse sind vorhanden.")


def own_files(ctx: Context) -> None:
    """Erklärt eigene Kursdateien und zeigt, welche gefunden wurden."""
    folder = ctx.paths.static / FOLDER
    names = own_names(ctx.config)
    found, wrong = [], []
    for name in names:
        try:
            item = read_own(ctx.paths.static, name, aliases(ctx.config))
        except OwnFileError as exc:
            wrong.append(str(exc))
        else:
            if item is not None:
                found.append(f"{name}.csv (bis {item[0].index[-1]:%d.%m.%Y})")
    for text in wrong:
        st.error(text)
    with st.expander("Eigene Kurse verwenden, zum Beispiel aus einem lizenzierten Datendienst"):
        st.markdown(
            "Für den Einsatz in einem Family Office oder einer Stiftung lassen sich die Kurse von "
            "Yahoo Finance und Tiingo durch eigene Dateien ersetzen:\n"
            f"1. Je Anlageklasse eine CSV-Datei in `{folder}` ablegen, zum Beispiel `gold.csv`.\n"
            "2. Erste Zeile `Datum;EUR`, danach je Zeile Datum und Gesamtertragsindex. Die zweite "
            "Überschrift nennt die Währung. Für die laufende Empfehlung genügen 61 Monatswerte.\n"
            "3. Links auf „Neue Daten laden“ klicken. Eigene Dateien haben Vorrang.\n"
            "4. Wer Yahoo und Tiingo gar nicht abrufen will, schaltet unten „Gewerbliche Nutzung“ "
            "ein und legt auch `us_equity_price.csv` ab (S&P 500, Tageswerte).\n"
            "5. Statt vieler Dateien genügt auch eine gemeinsame `alle.csv`; die Vorlage steht "
            "unten."
        )
        st.caption("Mögliche Dateinamen: " + ", ".join(f"{n}.csv" for n in names))
        st.write("Gefunden: " + (", ".join(found) if found else "keine eigenen Dateien."))


def _years(value: float) -> str:
    whole = max(1, round(value))
    return f"{whole} Jahr" if whole == 1 else f"{whole} Jahre"


def group_share(ctx: Context, rec: View, variant: str, group: str) -> float:
    """Zielgewicht einer Gruppe, zum Beispiel aller Aktien."""
    weights = rec.tables["targets"][variant].fillna(0.0)
    assets = ctx.config.universe.assets
    return float(sum(w for a, w in weights.items() if assets[str(a)].group == group))


def quota_editor(ctx: Context) -> tuple[dict[str, tuple[float, float]], str | None]:
    """Eingabe der Quoten; liefert sie und gegebenenfalls eine Fehlermeldung (E-160)."""
    with st.expander(
        "Quoten aus einer Anlagerichtlinie (Mindest- und Höchstanteile)",
        expanded=bool(ctx.config.base.quotas),
        key="quota_box",
        on_change="rerun",
    ):
        st.caption(
            "Zum Beispiel höchstens 30 % Aktien. Leere Felder heißen: keine Vorgabe. Die Quoten "
            "gelten für das Ziel, die Auftragsliste und den Monatsbericht; auch die "
            "Makro-Anpassung hält sie ein. Bei der Fremdwährung zählt der ungesicherte Anteil: Das "
            "Tool nennt den Betrag, den du über abgesicherte Anteilsklassen halten solltest."
        )
        frame = quota_frame(ctx)
        edited = st.data_editor(
            frame,
            hide_index=True,
            disabled=["Gruppe"],
            height=35 * len(frame) + 38,
            width=560,
            key="quota_editor",
        )
    try:
        return parse_quotas(edited), None
    except ValueError as exc:
        return {}, f"Quoten: {exc}"


def real_text(statistics: pd.DataFrame, profile: str) -> str:
    """Rendite nach Inflation oder ein Strich, wenn die Preisreihe fehlt."""
    value = float(statistics.loc[profile, REAL]) if REAL in statistics.columns else float("nan")
    return "–" if value != value else pct(value)


def page_profile(ctx: Context, rec: View | None) -> None:
    """Anlegerprofil: Fragen, Vorschlag, Vergleich, Ausschlüsse."""
    page_title(
        "Mein Profil",
        "Wie viel Schwankung passt zu dir? Drei Angaben ergeben einen Vorschlag. Entscheiden "
        "musst du selbst.",
    )
    profiles = ctx.config.base.profiles
    history = profile_statistics_table(ctx.view("backtest"))
    recent = profile_statistics_table(ctx.view("backtest"), "ab 2008")
    cash = float("nan") if rec is None else float(rec.values.get("cash_rate") or float("nan"))
    proposal = profile_questions(ctx, rec)
    for reason in [] if proposal is None else proposal.reasons:
        st.caption(reason)
    if not history.empty:
        st.markdown("### Die Profile im Vergleich")
        today = todays_losses(ctx)
        ui.comparison(
            [
                (
                    f"{p.label}: {p.text}",
                    *(
                        "nach dem ersten Datenlauf"
                        if cash != cash
                        else " bis ".join(
                            de(x * 100, 1)
                            for x in expected_range(careful_premium(history, k), cash)
                        )
                        + " %",
                        pct(history.loc[k, "Größter Verlust"], 0),
                        pct(-possible_loss(history, k, today), 0),
                        _years(float(history.loc[k, "Längste Durststrecke (Monate)"]) / 12),
                        pct(recent.loc[k, "Rendite p. a."]),
                        real_text(recent, k),
                        f"{p.min_years} Jahre",
                    ),
                )
                for k, p in profiles.items()
                if k in history.index
            ],
            (
                "Grobe Erwartung pro Jahr",
                "Größter Rückgang seit 1973 (Näherung)",
                "Möglicher Rückgang",
                "Längste Durststrecke",
                "Rendite pro Jahr seit 2008",
                "Dieselbe Rendite nach Inflation",
                "Mindestdauer",
            ),
        )
        st.caption(
            "Rückblick ohne Makro-Anpassung, nach Handelskosten, vor Steuern und, wo nicht anders "
            "genannt, vor Inflation; bis 2019 teils aus "
            "Ersatzreihen und berechneten Anleiherenditen, deshalb eine Näherung. "
            + bitcoin_text(ctx)
            + "„Grobe Erwartung“ ist der heutige Geldmarktzins plus "
            "der halbe bis ganze frühere Vorsprung ohne Bitcoin, abzüglich "
            f"{de(FUND_COSTS * 100, 2)} % Fondskosten. „Möglicher Rückgang“ ist der größere von "
            "zwei Werten: der größte Rückgang im Rückblick, in dem sich die Gewichte mit der Zeit "
            "änderten, erhöht um ein Viertel; oder der größte Rückgang, den die heutigen Gewichte "
            "deiner Umsetzung über die ganze Zeit gehabt hätten, bei deinem Profil samt der Fonds, "
            "die du behalten darfst. Mit ihm vergleicht das Tool deine "
            "Grenze. Alle Rückgänge sind aus "
            "Monatsendwerten gerechnet; innerhalb eines Monats kann es tiefer gehen. Das ist "
            "keine Prüfung, ob eine Anlage für dich geeignet ist."
        )
        if hint := tested_with(ctx.view("backtest"), ctx.config):
            st.warning(hint)
    st.markdown("### Festlegen")
    keys = list(profiles)
    picked = st.radio(
        "Profil",
        keys,
        index=keys.index(ctx.config.base.profile),
        format_func=lambda k: f"{profiles[k].label}: {profiles[k].text}",
        key="profile_choice",
    )
    names = {k: a.name for k, a in ctx.config.universe.assets.items()}
    options = [a for a in ctx.config.universe.enabled_assets() if a != "cash"]
    exclude = st.multiselect(
        "Diese Anlagen will oder darf ich nicht halten (Anlagerichtlinie)",
        options,
        default=ctx.config.base.exclude,
        format_func=lambda a: names[a],
        placeholder="nichts ausgeschlossen",
        select_all=False,
        key="exclude_choice",
    )
    split = st.radio(
        "Umsetzung",
        list(EQUITY_SPLITS),
        index=list(EQUITY_SPLITS).index(ctx.config.base.equity_split),
        format_func=lambda k: EQUITY_SPLITS[k],
        captions=implementation_captions(ctx, str(picked), exclude)
        if check_exclusions(ctx.config, str(picked), exclude) is None
        else [IMPLEMENTATION_TEXT[k] for k in EQUITY_SPLITS],
        key="split_choice",
    )
    if check_exclusions(ctx.config, str(picked), exclude) is None and (
        text := fit_warning(ctx, str(picked), str(split), exclude)
    ):
        st.warning(text)
    st.caption(
        "Die Anteile von Aktien, Anleihen und Sachwerten bleiben bei jeder Wahl gleich. Was darin "
        "steckt, ändert sich, und damit auch die Schwankung. " + split_history(ctx)
    )
    currencies = ctx.config.currency.supported
    currency = st.selectbox(
        "Basiswährung",
        currencies,
        index=currencies.index(ctx.config.currency.base),
        key="currency_choice",
        width=240,
        help="Die Währung, in der du rechnest und lebst. Anleihen werden gegen sie abgesichert.",
    )
    if currency != "EUR":
        st.caption(
            f"Die Beispielfonds und die Kennzahlen oben gelten für Euro. Für {currency} brauchst "
            "du passende Anteilsklassen."
        )
    quotas, quota_error = quota_editor(ctx)
    problem = check_exclusions(ctx.config, str(picked), exclude) or quota_error
    if problem is None:
        try:
            with_choice(ctx.config, str(picked), exclude, str(split), str(currency), quotas)
        except ValueError as exc:
            problem = str(exc)
    if problem:
        st.error(problem)
    base = ctx.config.base
    same = quotas == base.quotas and (picked, set(exclude), split, currency) == (
        base.profile,
        set(base.exclude),
        base.equity_split,
        ctx.config.currency.base,
    )
    if st.button("Profil übernehmen", type="primary", disabled=same or problem is not None):
        try:
            with st.spinner("Empfehlung wird neu gerechnet …"):
                choose_profile(ctx, str(picked), exclude, str(split), str(currency), quotas)
        except ValueError as exc:
            st.error(f"Nicht übernommen, es gilt weiter das bisherige Profil. {exc}")
            return
        st.session_state["setup_note"] = (
            "Profil übernommen. Die Übersicht zeigt die neue Aufteilung."
        )
        st.rerun()


def page_track(ctx: Context) -> None:
    """Entwicklung des eigenen Vermögens und Gesamtsicht über alle Mandate (E-210, E-211)."""
    page_title(
        "Mein Verlauf",
        "Was ist aus deinem Geld geworden? Gerechnet ohne Ein- und Auszahlungen.",
    )
    currency = ctx.config.currency.base
    result, compared, problem = own_track(ctx.config, ctx.paths)
    if problem:
        st.error(problem + " Mit dem nächsten Speichern beginnt der Verlauf neu.")
    elif result is None:
        st.info(NOT_YET)
    else:
        ui.facts(
            {
                f"Wert am {result.end:%d.%m.%Y}": money(result.value, currency),
                f"Rendite seit {result.start:%d.%m.%Y}": pct(result.total),
                **({} if result.annual != result.annual else {"Pro Jahr": pct(result.annual)}),
                "Gewinn oder Verlust": money(result.gain, currency, True),
                "Ein- und Auszahlungen": money(result.flows, currency, True),
            }
        )
        st.html("<div style='height:.8rem'></div>")
        st.write(comparison_text(compared))
        figure = go.Figure(
            go.Scatter(
                x=result.index.index,
                y=result.index * 100,
                mode="lines+markers",
                line={"color": BLUE, "width": 2},
                hovertemplate="%{x|%d.%m.%Y}: %{y:.1f}<extra></extra>",
            )
        )
        figure.update_layout(
            height=300, margin={"l": 10, "r": 10, "t": 30, "b": 10}, title="Wert von 100 am Anfang"
        )
        months = (result.end - result.start).days / 30.4
        figure.update_xaxes(tickformat="%m/%Y", dtick=f"M{max(1, round(months / 10))}")
        st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})
        st.caption(HOW)
    entries = [] if problem else read_track(ctx.paths.track)
    if entries:
        with st.expander("Alle Stände"):
            table = pd.DataFrame(
                {
                    "Tag": [f"{pd.Timestamp(e.day):%d.%m.%Y}" for e in entries],
                    "Wert": [money(e.value, e.currency) for e in entries],
                    "Ein- oder Auszahlung": [money(e.flow, e.currency, True) for e in entries],
                }
            )
            st.dataframe(table[::-1], hide_index=True, width="stretch")
            if st.button("Jüngsten Stand aus dem Verlauf entfernen", key="track_drop"):
                drop_last(ctx.paths.track)
                st.rerun()
    if len(mandates(ctx.paths)) < 2:
        return
    st.markdown("### Alle Mandate zusammen")
    table, groups, notes = overall(ctx.paths)
    if not table.empty:
        column = next(c for c in table.columns if c.startswith("Wert "))
        unit = column.removeprefix("Wert ")
        st.write(f"**Summe: {money(float(table[column].sum()), unit)}**, ohne Notreserven.")
        ui.comparison(
            [
                (
                    str(r["Mandat"]),
                    money(float(r[column]), unit),
                    f"{de(r['Anteil %'])} %",
                    "–" if r["Rendite %"] != r["Rendite %"] else f"{de(r['Rendite %'])} %",
                    str(r["seit"]),
                )
                for _, r in table.iterrows()
            ],
            ("Wert", "Anteil", "Rendite", "seit"),
        )
        st.markdown("**Gemeinsame Aufteilung**")
        ui.comparison(
            [
                (str(g), money(float(r[column]), unit), f"{de(r['Anteil %'])} %")
                for g, r in groups.iterrows()
            ],
            ("Wert", "Anteil"),
        )
    for note in notes:
        st.caption(note)
    st.download_button(
        "Gesamtbericht speichern (zum Drucken)",
        render_html(overall_markdown(ctx.paths), "Alle Mandate zusammen"),
        file_name="Gesamtbericht.html",
        mime="text/html",
    )


def page_explain() -> None:
    page_title(
        "So funktioniert es",
        "Das Video erklärt in wenigen Minuten Methode, Zielgewichte und Umsetzung. Vorkenntnisse "
        "sind nicht nötig.",
    )
    ui.explain_video()
    st.markdown("### Kurz gefasst")
    ui.steps(
        [
            (
                "Basis: für jedes Wetter gerüstet",
                "Vier Umfelder, je eine Gruppe passender Anlagen. Jede Gruppe trägt etwa gleich "
                "viel zum Risiko bei.",
            ),
            (
                "Umfeld: Wie wahrscheinlich ist welche Lage?",
                "Zwei Methoden schätzen, ob Wachstum und Inflation steigen oder fallen.",
            ),
            (
                "Anpassung: vorsichtig in Richtung der Lage",
                "Was vom wahrscheinlichen Umfeld profitiert, bekommt etwas mehr. Bei "
                "„Zurückhaltend“ bleibt die Anpassung klein, wenn die Methoden uneins sind. "
                "„Ausgewogen“ und „Stark“ bremsen bei teilweiser Einigkeit weniger, bei klarem "
                "Widerspruch genauso.",
            ),
            (
                "Umsetzen: einmal im Monat nachsehen",
                "Umgeschichtet wird erst ab 2 Prozentpunkten Abstand zum Ziel. Was noch ganz fehlt "
                "oder was du ausgeschlossen hast, kommt schon vorher dran.",
            ),
        ]
    )
    st.html("<div style='height:1rem'></div>")
    st.markdown(
        "**Was das Tool nicht kann:** Es sagt keine Kurse voraus. Im Backtest ist nicht belegt, "
        "dass die Makro-Anpassung mehr bringt als die Basis allein. Verluste sind möglich."
    )


OVERVIEW, PROFILE, EXPLAIN = "Übersicht", "Mein Profil", "So funktioniert es"
TRACK = "Mein Verlauf"
PAGES = [
    OVERVIEW,
    PROFILE,
    TRACK,
    "Umfeld",
    "Wie die Gewichte entstehen",
    "Schuldenzyklus",
    "Backtest",
    "Daten",
    EXPLAIN,
]


def broken_config(exc: Exception) -> None:
    """Ausweg, wenn eine Datei in ``config`` nicht mehr lesbar ist (E-143)."""
    log.exception("Konfiguration nicht lesbar")
    st.error(
        "Eine Datei im Ordner „config“ ist beschädigt oder enthält einen ungültigen Wert. Daten, "
        "Portfolio und Schlüssel sind davon nicht betroffen."
    )
    root = Path(os.environ.get("NAVIGATOR_ROOT") or Path.cwd())
    bundle = bundle_dir()
    if bundle.resolve() == root.resolve():
        st.write("Bitte die Datei im Projektordner berichtigen.")
    elif st.button("Mitgelieferte Konfiguration wiederherstellen", type="primary"):
        restore_config(root, bundle)
        st.rerun()
    else:
        st.caption("Deine geänderten Dateien bleiben daneben als Sicherung (.bak) erhalten.")
    with st.expander("Einzelheiten"):
        st.code(str(exc)[:2000], language=None)


def _mismatch(ctx: Context, rec: View) -> bool:
    """Gehört das Ergebnis zu einem anderen Profil? Vor den Startentscheidungen zählt das nicht."""
    if rec.values.get("scenario") or not choices_made(ctx.config, ctx.paths):
        return False
    return needs_recompute(ctx, rec)


def main() -> None:
    st.set_page_config(page_title="Allokations-Navigator", layout="wide")
    ui.apply_style()
    if not allowed_request(st.context.headers.get("Host"), st.query_params.get("t")):
        st.error("Kein Zugriff. Bitte das Programm über sein Symbol starten.")
        return
    try:
        ctx = context_from_env()
    except (ValueError, OSError, yaml.YAMLError) as exc:
        broken_config(exc)
        return
    ui.brand()
    rec = ctx.view("recommend")
    if needs_setup(ctx):
        setup_screen(ctx)
        return
    first = os.environ.get("NAVIGATOR_PAGE", OVERVIEW)  # Startseite, für Prüfungen
    page = st.sidebar.radio(
        "Seiten",
        PAGES,
        index=PAGES.index(first) if first in PAGES else 0,
        key="page",
        label_visibility="collapsed",
    )
    if (before := st.session_state.get("last_page")) != page:  # neue Seite immer von oben zeigen
        st.session_state["last_page"] = page
        # In schmalen Fenstern liegt die Seitenleiste über der Seite: nach der Auswahl einklappen.
        fold = (
            "if (innerWidth <= 768) document.querySelector('[data-testid="
            "stSidebarCollapseButton] button')?.click();"
            if before is not None
            else ""
        )
        st.html(
            f"<script>/* {page} */ {fold} for (const wait of [0, 100, 300, 600]) setTimeout(() => "
            "document.querySelector('[data-testid=stMain]')?.scrollTo(0, 0), wait)</script>",
            unsafe_allow_javascript=True,
        )
    if ctx.demo:
        st.error(
            "DEMO-DATEN: synthetische Reihen, keine Aussage über Märkte, Regime oder Backtests."
        )
    job_banner(ctx)
    busy = (job := jobs.current()) is not None and job.running
    needs_result = page not in ("Daten", EXPLAIN, PROFILE, TRACK)
    if rec is not None and not rec.current:
        if needs_result:
            st.warning(OUTDATED.format(START))
        rec = None
    elif rec is None and not busy and needs_result:
        empty_state(ctx)
    asof = None if rec is None else pd.Timestamp(str(rec.values["asof"]))
    mandate_panel(ctx, busy)
    side_panel(ctx, primary=asof is None or asof < month_end(None))
    settings = sidebar(ctx)
    if settings["run"]:
        with st.spinner("Szenario wird gerechnet …"):
            st.session_state["scenario"] = (
                settings["scenario"],
                scenario(ctx, *settings["scenario"]),
            )
    if settings["changed"]:
        key, view = st.session_state.get("scenario", (None, None))
        if key == settings["scenario"]:
            rec = view
        else:
            st.info("Noch nicht gerechnet: Gezeigt wird weiter die Konfiguration.")
    variant = str(settings["variant"])
    if rec is not None and variant not in rec.values["checks"]:
        st.warning(
            f"Für die Variante „{variant_label(variant)}“ fehlen Daten. Gezeigt wird "
            f"„{variant_label(str(rec.values['main']))}“."
        )
        variant = str(rec.values["main"])
    problem = settings_problem(ctx.paths, ctx.config)
    if problem:
        st.error(problem)
    elif rec is not None and _mismatch(ctx, rec):
        st.warning("Das Ergebnis gehört noch zu einem anderen Anlegerprofil.")
        if st.button("Mit meinem Profil neu rechnen", type="primary"):
            try:
                with st.spinner("Empfehlung wird gerechnet …"):
                    recompute(ctx)
                    refresh_report(ctx)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.rerun()
    signals = "" if rec is None else str(rec.values.get("signals_hash") or "")
    if signals and signals != ctx.config.config_hash and needs_result:
        st.warning(
            "Die Konfiguration wurde seit dem letzten Datenlauf geändert, zum Beispiel durch ein "
            f"Update. Bitte links auf „{START}“ klicken, damit das Ergebnis dazu passt."
        )
    if page == PROFILE:
        page_profile(ctx, rec)
    elif page == TRACK:
        page_track(ctx)
    elif page == OVERVIEW:
        page_overview(ctx, rec, variant)
    elif page == "Umfeld":
        page_regime(ctx, rec, variant)
    elif page == "Wie die Gewichte entstehen":
        page_derivation(ctx, rec, variant)
    elif page == "Schuldenzyklus":
        page_debt(ctx)
    elif page == "Backtest":
        page_backtest(ctx, variant)
    elif page == "Daten":
        page_data(ctx, rec)
    else:
        page_explain()


def empty_state(ctx: Context) -> None:
    """Noch kein Ergebnis: sagt, was als Nächstes zu tun ist."""
    if snapshot_path(ctx.paths.reports, "recommend").exists():
        ui.hero(
            "Ergebnis nicht lesbar",
            "Bitte die Daten neu laden",
            "Die Datei mit deiner letzten Empfehlung ist beschädigt. Portfolio, Profil und Verlauf "
            "sind nicht betroffen. Ein neuer Lauf stellt das Ergebnis wieder her.",
            "",
        )
        start_button(ctx, "monthly", START, "run_monthly_broken", primary=True)
        return
    ui.hero(
        "Noch keine Empfehlung",
        "Lade die Daten für deine erste Empfehlung",
        "Der erste Lauf holt Makrodaten und Kurse und dauert zehn bis fünfzehn Minuten. Solange "
        "kannst du dir unter „So funktioniert es“ das Erklärvideo ansehen.",
        "",
    )
    start_button(ctx, "monthly", START, "run_monthly_empty", primary=True)


def run() -> None:
    """Startet die Oberfläche; in der Anwendung erscheinen Fehler verständlich auf Deutsch."""
    if os.environ.get("NAVIGATOR_FRIENDLY_ERRORS") != "1":
        main()
        return
    try:
        main()
    except Exception as exc:  # Fehler nie als englische Fehlerseite zeigen
        log.exception("Fehler in der Oberfläche")
        st.error(
            "Diese Ansicht konnte nicht gezeigt werden. Deine Daten sind davon nicht betroffen. "
            f"Meist hilft es, links auf „{START}“ zu klicken oder das Programm neu zu starten."
        )
        with st.expander("Einzelheiten für die Fehlersuche"):
            st.code("".join(traceback.format_exception(exc)), language=None)


run()
