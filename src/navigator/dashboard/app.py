"""Allokations-Navigator: Dashboard mit sechs Reitern (Spezifikation 9.4).

Start: ``navigator dashboard [--demo]``. Liest die Schnappschüsse von ``navigator monthly``
(oder der Einzelbefehle). Vorn stehen Lage, Handlungsbedarf und empfohlene Gewichtung; Methode,
Schuldenzyklus und Szenarien liegen in den Experteneinstellungen. Änderungen dort werden nicht
in die Konfiguration geschrieben, sondern als Szenario gerechnet.
"""

from __future__ import annotations

import os
import signal
from collections.abc import Mapping
from functools import partial
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from navigator import jobs
from navigator.allocation.chain import CONVICTION_NOTE, QUADRANT_LABELS
from navigator.allocation.recommend import month_end, variant_label
from navigator.backtest.metrics import metrics_display
from navigator.backtest.run import BASE, MAIN
from navigator.config import QUADRANTS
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
    action_plan,
    agreement,
    context_from_env,
    portfolio_frame,
    regime_history,
    save_portfolio,
    scenario,
)
from navigator.formatting import de, pct
from navigator.reporting.views import View, allocation_table, evidence_text, latest_debt

BLUE, ORANGE, AQUA, YELLOW, GREY = "#257de0", "#f47230", "#00b894", "#f2a600", "#8a8a8a"
COLORS = {
    "disinflationary_boom": BLUE,
    "reflation": ORANGE,
    "deflationary_bust": AQUA,
    "stagflation": YELLOW,
    "financial_stress": GREY,
}
LABELS = {**QUADRANT_LABELS, "financial_stress": "Finanzstress"}
SERIES_COLORS = [ORANGE, BLUE, AQUA, YELLOW, "#ee7fac", "#008a17", "#6a4ce2", "#ec4647", GREY]
METHODS = {"ab": "A mit Bestätigung durch B", "a": "nur Methode A", "b": "nur Methode B"}
LIGHT_STYLE = {
    "grün": "color:#0a8a1c;font-weight:600",
    "rot": "color:#dc3c3d;font-weight:600",
}
BACKTEST = "Backtest rechnen (einige Minuten)"
OUTDATED = "Dieses Ergebnis stammt aus einer früheren Programmfassung. Bitte neu rechnen: „{}“."


def _cell(value: float, digits: int) -> str:
    """Zahl für die Tabelle: Komma, Tausenderpunkt, nie „−0,0“."""
    if pd.isna(value):
        return ""
    text = f"{round(float(value), digits) + 0.0:,.{digits}f}"
    return text.translate(str.maketrans(",.-", ".,−"))


def show(
    table: pd.DataFrame, digits: Mapping[str, int] | int = 1, index: bool = False, **kwargs: Any
) -> None:
    """Tabelle mit deutschem Zahlenformat und farbiger Ampel."""
    style = table.style
    for column in table.columns:
        if pd.api.types.is_numeric_dtype(table[column]):
            n = digits if isinstance(digits, int) else digits.get(str(column), 1)
            style = style.format(partial(_cell, digits=n), subset=[column])
    if "Ampel" in table.columns:
        style = style.map(lambda v: LIGHT_STYLE.get(str(v).split(" ")[0], ""), subset=["Ampel"])
    if "Begründung" in table.columns:  # feste Tabelle, weil nur dort lange Texte umbrechen
        st.table(style)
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
        margin={"t": 40, "b": 10},
        bargap=0,
        legend={"orientation": "h", "y": -0.25},
    )
    return fig


# ----------------------------------------------------------------- Seitenleiste
def sidebar(ctx: Context) -> dict[str, Any]:
    """Experteneinstellungen; Änderungen werden als Szenario gekennzeichnet."""
    cfg = ctx.config
    target = cfg.base.outputs["target_weights"]
    main = str(cfg.base.outputs.get("main_variant", "ab"))
    currencies = ["EUR", "USD", "CHF", "GBP"]
    box = st.sidebar.expander("Experteneinstellungen")
    box.caption("Für die normale Nutzung nicht nötig. Voreingestellt ist die Hauptempfehlung.")
    method = box.selectbox(
        "Methode",
        list(METHODS),
        index=list(METHODS).index(main.removesuffix("+overlay")),
        format_func=lambda k: METHODS[k],
    )
    show_overlay = box.toggle(
        "Schuldenzyklus einbeziehen",
        value=main.endswith("+overlay"),
        help="Verschiebt Gewichte nach der manuellen Einschätzung in config/debt_cycle.yaml.",
    )
    strength = box.slider(
        "Stärke des Schuldenzyklus", 0.0, 1.0, float(cfg.debt_cycle.overlay_strength), 0.05
    )
    base_method = box.selectbox("Basisallokation", list(BASES), format_func=lambda k: BASES[k])
    te = box.slider(
        "Tracking Error höchstens", 0.005, 0.08, float(target["tracking_error_max"]), 0.005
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
        run = st.sidebar.button("Szenario berechnen (etwa eine Minute)")
    desktop = os.environ.get("NAVIGATOR_DESKTOP") == "1"  # dort endet es mit dem Fenster
    if not desktop and st.sidebar.button("Programm beenden"):
        jobs.stop()
        st.sidebar.success("Programm beendet. Dieses Fenster kann geschlossen werden.")
        os.kill(os.getpid(), signal.SIGTERM)
    return {
        "variant": f"{method}{'+overlay' if show_overlay else ''}",
        "changed": changed,
        "run": run,
        "scenario": (float(strength), str(base_method), float(te), str(currency)),
    }


# ----------------------------------------------------------------- Reiter
def tab_overview(ctx: Context, rec: View | None, variant: str) -> None:
    if rec is None:
        return
    v = rec.values
    stamp = pd.Timestamp(str(v["asof"]))
    currency = str(v["base_currency"])
    st.subheader(f"Empfehlung zum Stichtag {stamp:%d.%m.%Y}")
    if v.get("scenario"):
        st.warning(f"SZENARIO (nicht die Konfiguration): {v['scenario']}")
    if stamp < month_end(None):
        st.warning(
            f"Seit dem Stichtag ist ein weiterer Monat abgeschlossen. Für den Stand "
            f"{month_end(None):%d.%m.%Y} bitte links auf „{START}“ klicken."
        )
    st.markdown(str(v["situation"]))
    st.caption(evidence_text(ctx.view("backtest"), ctx.config, variant))
    if variant != v["main"]:
        st.info(
            f"Angezeigt wird die Variante „{variant_label(variant)}“, nicht die "
            f"Hauptempfehlung „{variant_label(str(v['main']))}“."
        )
    if not v.get("scenario"):
        section_portfolio(ctx, rec, variant, currency)

    st.markdown("### Empfohlene Gewichtung")
    amount = st.number_input(
        f"Anlagebetrag in {currency} (optional)", min_value=0.0, value=0.0, step=1000.0
    )
    table = allocation_table(rec, variant, amount or None)
    show(table.set_index("Klasse"), {"Betrag": 0})
    failed = [k for k, ok in v["checks"][variant].items() if not ok]
    st.caption(
        "Ampel: grün = mindestens 1 Prozentpunkt über der Basis, rot = mindestens 1 darunter, "
        "Pfeil = Veränderung zum Vormonat. "
        f"Geschätzte Volatilität {pct(v['volatility'][variant])} pro Jahr. Prüfungen "
        + ("eingehalten" if not failed else "VERLETZT: " + ", ".join(failed))
        + ". Das Tool setzt eine Methode um; es ist keine Anlageberatung."
    )
    for note in v["target_notes"][variant]:
        st.info(note)
    st.plotly_chart(weights_chart(table), width="stretch")


def weights_chart(table: pd.DataFrame) -> go.Figure:
    """Zielgewichte als Balken, Basis als Strich."""
    fig = go.Figure(
        go.Bar(
            x=table["Ziel %"],
            y=table["Klasse"],
            orientation="h",
            marker={"color": BLUE, "cornerradius": 4},
            name="Ziel",
            text=[de(x) for x in table["Ziel %"]],
            textposition="inside",
            insidetextanchor="start",
            textangle=0,
            textfont={"color": "#ffffff"},
            hovertemplate="%{y}: Ziel %{x:.1f} %<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=table["Basis %"],
            y=table["Klasse"],
            mode="markers",
            marker={"symbol": "line-ns", "size": 16, "line": {"width": 2, "color": ORANGE}},
            name="Basis",
            hovertemplate="%{y}: Basis %{x:.1f} %<extra></extra>",
        )
    )
    fig.update_layout(
        height=36 * len(table) + 90,
        margin={"t": 40, "l": 10},
        bargap=0.45,
        yaxis={"autorange": "reversed"},
        xaxis={"title": "Gewicht in %", "zeroline": True},
        legend={"orientation": "h", "y": 1.06},
        separators=",.",
    )
    return fig


def section_portfolio(ctx: Context, rec: View, variant: str, currency: str) -> None:
    """Handlungsbedarf zum eigenen Portfolio und Eingabe des Portfolios."""
    st.markdown("### Was ist zu tun?")
    frame, error = portfolio_frame(ctx)
    exists = ctx.paths.portfolio.exists()
    if error:
        st.error(f"Portfolio nicht lesbar: {error}")
    elif not exists:
        st.info("Noch kein Portfolio hinterlegt. Unten eintragen, dann steht hier, was zu tun ist.")
    else:
        plan = action_plan(ctx, rec, variant)
        assert plan is not None
        (st.warning if plan.needed else st.success)(plan.message)
        for note in plan.notes:
            st.caption(note)
        moves = plan.table[plan.table["Aktion"] != "–"] if plan.needed else plan.table
        columns = {
            "Klasse": moves["Klasse"],
            "Aktion": moves["Aktion"],
            "Ist %": moves["Ist"] * 100,
            "Neu %": moves["Neu"] * 100,
            "Ziel %": moves["Ziel"] * 100,
        }
        if "Betrag" in moves.columns:
            columns[f"Betrag {currency}"] = moves["Betrag"]
        trades = pd.DataFrame(columns)
        if plan.needed:
            show(trades, {f"Betrag {currency}": 0}, key="trades_table")
        else:
            with st.expander("Vergleich Ist und Ziel"):
                show(trades, {f"Betrag {currency}": 0}, key="trades_table")
    with st.expander("Mein Portfolio", expanded=not exists or error is not None):
        st.caption(
            f"Heutiger Wert je Klasse in {currency}, oder Prozentwerte, die zusammen 100 ergeben. "
            f"Gespeichert wird nur auf diesem Rechner (`{ctx.paths.portfolio.name}`)."
        )
        edited = st.data_editor(
            frame,
            hide_index=True,
            disabled=["Klasse"],
            width="stretch",
            height=35 * len(frame) + 38,
            column_config={
                "Betrag": st.column_config.NumberColumn(
                    min_value=0.0, step=0.01, format="localized"
                )
            },
            key="portfolio_editor",
        )
        st.caption(f"Summe: {_cell(float(edited['Betrag'].fillna(0).sum()), 2)}")
        if st.button("Portfolio speichern", type="primary"):
            try:
                save_portfolio(ctx, edited)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.rerun()


def tab_regime(ctx: Context, rec: View | None) -> None:
    st.subheader("Regime")
    if rec is not None:
        st.markdown(str(rec.values["situation"]))
        probs = rec.tables["probs"].rename(columns={"a": "Methode A %", "b": "Methode B %"}) * 100
        show(probs, 0, index=True)
    st.caption(f"Überzeugung = Übereinstimmung beider Methoden. {CONVICTION_NOTE}")
    a, b = regime_history(ctx)
    if a is None or b is None:
        st.info("Noch keine Regime-Historie. Bitte links auf „Neue Daten laden“ klicken.")
        return
    st.plotly_chart(regime_bands(a["regime"], "Methode A (Makrodaten weltweit)"), width="stretch")
    st.plotly_chart(regime_bands(b[("B", "regime")], "Methode B (Statistik, USA)"), width="stretch")
    rate, table = agreement(b)
    st.metric("Übereinstimmung von A und B über die Historie", pct(rate, 0))
    if ("vergleich", "begruendung") in b.columns:
        last = b[("vergleich", "begruendung")].dropna()
        if not last.empty:
            st.markdown("**Warum die Methoden aktuell abweichen**")
            st.write(str(last.iloc[-1]))
    with st.expander("Kreuztabelle (Zeilen: A, Spalten: B, Anzahl Monate)"):
        show(table.rename(index=LABELS, columns=LABELS), 0, index=True)
    report = ctx.markdown("regime_b_latest.md")
    if report:
        with st.expander("Bericht Methode B und Vergleich"):
            st.markdown(report)


def tab_debt(ctx: Context) -> None:
    st.subheader("Schuldenzyklus")
    debt = ctx.csv("debt_history.csv", parse_dates=["date"])
    if debt is None:
        st.info("Noch kein Schuldenzyklus. Bitte links auf „Neue Daten laden“ klicken.")
        return
    st.caption(
        "Der Schuldenzyklus ist in der Hauptempfehlung nicht enthalten. Einbeziehen lässt er sich "
        "in den Experteneinstellungen."
    )
    fig = go.Figure()
    for color, (country, frame) in zip(SERIES_COLORS, debt.groupby("country"), strict=False):
        fig.add_trace(
            go.Scatter(
                x=frame["date"],
                y=frame["score"],
                name=str(country),
                mode="lines",
                line={"width": 2, "color": color},
            )
        )
    fig.update_layout(
        height=340,
        title="Schuldenstress (0 = entspannt, 100 = kritisch)",
        margin={"t": 40},
        hovermode="x unified",
        separators=",.",
    )
    st.plotly_chart(fig, width="stretch")
    last = latest_debt(debt)
    rows = []
    for country in ctx.config.debt_cycle.score.countries:
        entry = ctx.config.debt_cycle.assessments.get(country, {})
        rows.append(
            {
                "Land": country,
                "Score": last["score"].get(country),
                "gemessen": last["phase"].get(country) if "phase" in last else None,
                "manuell": entry.get("phase"),
                "Gegenposition": entry.get("counter_position", ""),
            }
        )
    show(pd.DataFrame(rows))
    report = ctx.markdown("debt_latest.md")
    if report and "## Warnungen" in report:
        warn = report.split("## Warnungen", 1)[1].split("## ", 1)[0]
        st.warning(warn.strip())


def tab_recommend(rec: View | None, variant: str) -> None:
    if rec is None:
        return
    v = rec.values
    st.subheader("Woher die Gewichte kommen")
    if v.get("scenario"):
        st.warning(f"SZENARIO (nicht die Konfiguration): {v['scenario']}")
    st.caption(
        f"Variante: {variant_label(variant)}. Ziel = Basis + Schuldenzyklus + Beiträge der vier "
        "Umfelder, ohne Rest."
    )
    detail = rec.tables[f"detail:{variant}"]
    parts = rec.tables[f"parts:{variant}"]
    names = detail["Klasse"].to_dict()
    order = parts["Ziel"].sort_values(ascending=False).index
    largest = str((parts["Ziel"] - parts["Basis"]).abs().idxmax())
    asset = st.selectbox(
        "Klasse", list(order), index=list(order).index(largest), format_func=lambda a: names[a]
    )
    row = parts.loc[asset] * 100
    st.write(str(detail.loc[asset, "Begründung"]))
    steps = {"Schuldenzyklus": float(row["Overlay"])}
    steps |= {QUADRANT_LABELS[q]: float(row[q]) for q in QUADRANTS}
    if not variant.endswith("+overlay"):
        steps.pop("Schuldenzyklus")
    total = float(row["Ziel"] - row["Basis"])
    fig = go.Figure(
        go.Waterfall(
            x=[*steps, "Abweichung gesamt"],
            measure=["relative"] * len(steps) + ["total"],
            y=[*steps.values(), 0],
            text=[de(x, 2, True) for x in [*steps.values(), total]],
            textposition="outside",
            increasing={"marker": {"color": BLUE}},
            decreasing={"marker": {"color": ORANGE}},
            totals={"marker": {"color": GREY}},
            connector={"line": {"width": 1, "color": "#c2c2c2"}},
        )
    )
    fig.update_layout(
        height=360,
        title=f"{names[asset]}: Basis {de(row['Basis'])} %, Ziel {de(row['Ziel'])} % "
        "(Beiträge in Prozentpunkten)",
        margin={"t": 60},
        separators=",.",
    )
    st.plotly_chart(fig, width="stretch")
    st.markdown("**Zerlegung aller Klassen (Prozentpunkte)**")
    full = parts.loc[order].rename(columns={**QUADRANT_LABELS, "Overlay": "Schuldenzyklus"}) * 100
    full.insert(0, "Klasse", [names[a] for a in order])
    show(full, 2, key="parts_table")
    cols = st.columns(3)
    cols[0].metric("Volatilität pro Jahr", pct(v["volatility"][variant]))
    cols[1].metric("Tracking Error zur Basis", pct(v["tracking_error"][variant], 2))
    cols[2].metric("Anteil anders als die Basis", pct(v["active_share"][variant]))
    st.markdown("**Alle Varianten (Zielgewichte in %)**")
    targets = rec.tables["targets"].loc[order] * 100
    targets = targets[["base", *[c for c in targets.columns if c != "base"]]]
    targets = targets.rename(columns=lambda c: "Basis" if c == "base" else variant_label(str(c)))
    targets.insert(0, "Klasse", [names[a] for a in order])
    show(targets, key="variants_table")
    if "optimizer" in rec.tables:
        with st.expander("Gegenprobe mit einem Optimierer (ohne Einfluss auf die Empfehlung)"):
            check = rec.tables["optimizer"].reindex(order) * 100
            check.insert(0, "Klasse", [names[a] for a in order])
            st.caption("„von/bis“ zeigt, wie stark ein Optimierer allein durch Zufall schwankt.")
            show(check)
    st.markdown(f"**Währungen ({v['base_currency']})**")
    st.write(
        "Ungesicherter Anteil: "
        + ", ".join(f"{k} {pct(x)}" for k, x in sorted(v["exposure"].items()))
        + f" · Anteil der Wechselkurse am Risiko: {pct(v['currency_risk'])}"
    )
    currency = rec.tables["currency"].copy()
    currency.insert(0, "Klasse", [names.get(str(a), str(a)) for a in currency.index])
    show(currency)


def tab_backtest(ctx: Context) -> None:
    st.subheader("Backtest")
    bt = ctx.view("backtest")
    if bt is None:
        st.info(evidence_text(None, ctx.config))
        if ctx.view("recommend") is not None:
            start_button(ctx, "backtest", BACKTEST, "run_backtest")
        return
    if not bt.current:
        st.warning(OUTDATED.format(BACKTEST))
        start_button(ctx, "backtest", BACKTEST, "run_backtest")
        return
    st.markdown(evidence_text(bt, ctx.config))
    returns = bt.tables["returns"]
    returns.index = pd.to_datetime(returns.index)
    names = list(returns.columns)
    default = [n for n in (BASE, MAIN, "60/40 (EUR)") if n in names]
    chosen = st.multiselect("Strategien im Diagramm", names, default=default)
    fig = go.Figure()
    for name in chosen:
        fig.add_trace(
            go.Scatter(
                x=returns.index,
                y=(1 + returns[name].fillna(0)).cumprod(),
                name=name,
                line={"width": 2, "color": SERIES_COLORS[names.index(name) % len(SERIES_COLORS)]},
            )
        )
    fig.update_layout(
        height=420,
        yaxis={"type": "log", "dtick": "D2"},
        title="Wertentwicklung von 1 (logarithmische Skala, nach Kosten)",
        margin={"t": 40},
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.15},
        separators=",.",
    )
    st.plotly_chart(fig, width="stretch")
    regimes = bt.tables["regimes"]["regime"]
    regimes.index = pd.to_datetime(regimes.index)
    st.plotly_chart(
        regime_bands(regimes[regimes.index >= returns.index.min()], "Regime (Methode A)"),
        width="stretch",
    )
    for title, key in (
        ("Prüfzeitraum ab 2008", "metrics_test"),
        ("Entwicklung bis 2007 (teils synthetische Daten)", "metrics_dev"),
        ("Gesamt", "metrics_all"),
    ):
        st.markdown(f"**{title}**")
        show(metrics_display(bt.tables[key]), index=True)
    st.caption(
        "„Mehrrendite risikogleich“ ist der Vorsprung bei gleicher Volatilität wie die Basis. "
        "* = nicht umsetzbar."
    )
    v = bt.values
    placebo = bt.tables["placebo"]
    if not placebo.empty:
        reference = float(v["reference"]["IR"])
        hist = go.Figure(go.Histogram(x=placebo["IR"], nbinsx=40, marker_color=BLUE))
        hist.add_vline(
            x=reference, line_color=ORANGE, line_width=2, annotation_text="echte Strategie"
        )
        hist.update_layout(
            height=300,
            title=f"Zufallstest: Information Ratio bei zufälligem Timing "
            f"(p-Wert {de(v['placebo_p'], 3)})",
            margin={"t": 40},
            bargap=0.05,
            separators=",.",
        )
        st.plotly_chart(hist, width="stretch")
    st.markdown(f"**Deflated Sharpe** {de(v['deflated'], 3)} bei {v['n_trials']} Varianten.")
    st.caption(
        "Prüft nur, ob die Strategie eine Überrendite gegenüber Cash hatte, nicht ob sie besser "
        "als die Basis war. Dafür steht der Zufallstest."
    )
    st.markdown("**Sensitivität (Parameter ±50 %)**")
    show(metrics_display(bt.tables["sensitivity"]))


def tab_data(ctx: Context) -> None:
    from navigator.data.providers.private_infra import PrivateInfraStore

    st.subheader("Daten und Qualität")
    report = ctx.markdown("validation_latest.md")
    if report:
        st.markdown(report)
    else:
        st.info("Noch kein Prüfbericht. Bitte links auf „Neue Daten laden“ klicken.")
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


def main() -> None:
    st.set_page_config(page_title="Allokations-Navigator", layout="wide")
    st.html("<style>.stMainBlockContainer{padding-top:2.5rem}</style>")
    if not allowed_request(st.context.headers.get("Host"), st.query_params.get("t")):
        st.error("Kein Zugriff. Bitte das Programm über sein Symbol starten.")
        return
    ctx = context_from_env()
    st.title("Allokations-Navigator")
    if ctx.demo:
        st.error(
            "DEMO-DATEN: synthetische Reihen, keine Aussage über Märkte, Regime oder Backtests."
        )
    rec = ctx.view("recommend")
    if needs_setup(ctx):
        setup_screen(ctx)
        return
    job_banner(ctx)
    busy = (job := jobs.current()) is not None and job.running
    if rec is None and not busy:
        st.info(
            f"Noch keine Empfehlung. Links auf „{START}“ klicken; der erste Lauf dauert zehn "
            "bis fünfzehn Minuten."
        )
    elif rec is not None and not rec.current:
        st.warning(OUTDATED.format(START))
        rec = None
    asof = None if rec is None else pd.Timestamp(str(rec.values["asof"]))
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
    tabs = st.tabs(
        ["Übersicht", "Regime", "Schuldenzyklus", "Empfehlungen", "Backtest", "Daten und Qualität"]
    )
    with tabs[0]:
        tab_overview(ctx, rec, variant)
    with tabs[1]:
        tab_regime(ctx, rec)
    with tabs[2]:
        tab_debt(ctx)
    with tabs[3]:
        tab_recommend(rec, variant)
    with tabs[4]:
        tab_backtest(ctx)
    with tabs[5]:
        tab_data(ctx)


main()
