"""Monatsbetrieb (Spezifikation M8): ein Lauf ohne manuelle Eingriffe.

``navigator monthly`` führt nacheinander aus: Datenabruf, Validierung, Regime (A und B),
Schuldenzyklus, Empfehlung und Monatsbericht. Scheitert ein Schritt, laufen die übrigen
weiter, soweit sie nicht auf ihm aufbauen; der Bericht nennt jeden Schritt mit Status. Der
Bericht steht in ``reports/monthly_latest.md`` (und ``.html``) und wird je Stichtag unter
``reports/monthly/`` archiviert, die Empfehlung unter ``reports/snapshot/archive/``.
"""

from __future__ import annotations

import contextlib
import json
import shutil
import time
import traceback
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import pandas as pd

from navigator.allocation.base import WORLD_NAME
from navigator.allocation.holding import holding_risk
from navigator.allocation.portfolio import example_isins, read_portfolio, trade_plan
from navigator.allocation.profile import Answers, over_limit
from navigator.allocation.quotas import foreign_share, quota_table
from navigator.allocation.recommend import (
    BASE_ONLY,
    Precomputed,
    RecommendInputs,
    inputs_folder,
    main_variant,
    month_end,
    profile_losses,
    trades_markdown,
    variant_label,
)
from navigator.config import AppConfig, load_config
from navigator.data.own import OwnFileError, missing_own, own_or_excluded
from navigator.data.pipeline import FetchResult, NoConnectionError
from navigator.data.validate import markdown_table
from navigator.formatting import de, pct
from navigator.mandates import active_name, mandates
from navigator.orders import orders_blocked, outdated_values, write_suspicious
from navigator.paths import ProjectPaths, write_atomic
from navigator.positions import PositionsError, name_own_funds, read_positions
from navigator.reporting.html import render_html
from navigator.reporting.track import result_lines
from navigator.reporting.views import (
    View,
    allocation_table,
    bundle_table,
    confirmed_text,
    evidence_text,
    group_risk,
    load_view,
    profile_statistics_table,
    shown_phases,
    snapshot_path,
    strength_text,
    variant_probabilities,
)
from navigator.runlog import utc_now, write_run
from navigator.settings import (
    apply_settings,
    loss_limit,
    profile_text,
    read_answers,
    read_commercial,
    read_confirmed_prices,
    variant_level,
)

STEPS = {
    "Datenabruf": "Daten laden",
    "Validierung": "Daten prüfen",
    "Regime": "Regime bestimmen",
    "Schuldenzyklus": "Schuldenzyklus rechnen",
    "Empfehlung": "Empfehlung berechnen",
    "Monatsbericht": "Bericht schreiben",
    "Weitere Mandate": "Weitere Mandate rechnen",
}
"""Schritte des Monatslaufs mit Bezeichnung für das Dashboard."""


DONE = ("ok", "Hinweis", "Warnung")
"""Gelungen. „Hinweis“ berührt die Hauptempfehlung nicht, „Warnung“ schon (E-155)."""


@dataclass
class Step:
    """Ergebnis eines Schritts."""

    name: str
    status: str  # ok, Hinweis, Warnung, Fehler, übersprungen
    seconds: float
    message: str = ""


@dataclass
class MonthlyRun:
    """Alle Schritte eines Monatslaufs."""

    steps: list[Step] = field(default_factory=list)
    notes: dict[str, str] = field(default_factory=dict)
    progress: Path | None = None  # Fortschritt für das Dashboard

    def report(
        self, current: str = "", finished: bool = False, detail: str = "", share: float = 0.0
    ) -> None:
        """Schreibt den Fortschritt; ein Schreibfehler darf den Lauf nicht stören."""
        if self.progress is None:
            return
        state = {
            "current": current,
            "detail": detail,
            "share": share,  # erledigter Anteil des laufenden Schritts
            "steps": [asdict(s) for s in self.steps],
            "finished": finished,
            "ok": self.ok,
            "updated": time.time(),
        }
        with contextlib.suppress(OSError):
            write_atomic(self.progress, json.dumps(state, ensure_ascii=False))

    @property
    def ok(self) -> bool:
        return all(s.status in DONE for s in self.steps)

    def run(
        self, name: str, func: Callable[[], str | None], needs: list[str] | None = None
    ) -> bool:
        """Führt einen Schritt aus; ``needs`` nennt Schritte, die gelungen sein müssen."""
        failed = [n for n in needs or [] if not self.succeeded(n)]
        if failed:
            self.steps.append(Step(name, "übersprungen", 0.0, "wegen: " + ", ".join(failed)))
            return False
        self.report(name)
        start = time.monotonic()
        try:
            message = func() or ""
        except Exception as exc:
            # Erwartete Fehler tragen eine verständliche Meldung, andere nennen ihren Typ.
            detail = (
                str(exc)
                if isinstance(exc, (NoConnectionError, OwnFileError, SuspiciousPriceError))
                else traceback.format_exception_only(type(exc), exc)[-1].strip()
            )
            self.steps.append(Step(name, "Fehler", time.monotonic() - start, detail))
            return False
        status = next((x for x in ("Warnung", "Hinweis") if message.startswith(f"{x}:")), "ok")
        message = message.removeprefix(f"{status}: ")
        self.steps.append(Step(name, status, time.monotonic() - start, message))
        return True

    def succeeded(self, name: str) -> bool:
        """Ist der Schritt gelungen (auch mit Warnung)?"""
        return any(s.name == name and s.status in DONE for s in self.steps)


SHARED_REPORTS = (
    "validation_latest.*",
    "regime_*",
    "debt_*",
    "auffaellige_kurse.json",
)
"""Berichte, die für alle Mandate gleich sind."""


def run_monthly(
    config: AppConfig,
    paths: ProjectPaths,
    asof: pd.Timestamp | None = None,
    simulations: int | None = None,
    with_backtest: bool = False,
    progress: Path | None = None,
) -> MonthlyRun:
    """Der vollständige Monatslauf."""
    from navigator.allocation.recommend import load_and_recommend
    from navigator.allocation.recommend import write_report as write_recommend
    from navigator.data.pipeline import run_validation, update_data
    from navigator.data.pit import PitStore
    from navigator.regimes import method_b
    from navigator.regimes.method_a import load_and_run
    from navigator.regimes.method_a import write_report as write_a
    from navigator.reporting.debt import run_debt
    from navigator.reporting.debt import write_report as write_debt
    from navigator.reporting.views import recommendation_view

    run = MonthlyRun(progress=progress)
    ready = Precomputed()
    asof = month_end(asof)
    others = {k: name for k, name in mandates(paths).items() if k != paths.mandate}

    def step_update() -> str:
        def tell(done: int, total: int) -> None:
            if done % 5 == 0:
                run.report(
                    "Datenabruf", detail=f"{done} von {total} Reihen", share=done / max(1, total)
                )

        covered: set[str] = set()
        if read_commercial(paths):  # E-144: Kurse kommen ganz aus eigenen Dateien
            if absent := missing_own(config, paths.static):
                raise OwnFileError(
                    "Bei gewerblicher Nutzung kommen alle Kurse aus eigenen Dateien. Es fehlen: "
                    + ", ".join(absent)
                    + ". Auf der Seite „Daten“ gibt es eine Vorlage für alle Klassen."
                )
            covered = own_or_excluded(config, paths.static)
        results = update_data(config, paths, on_progress=tell)
        missing = [
            r.key
            for r in results
            if r.status == "fehlgeschlagen"
            and not r.optional
            and not (r.key.startswith("asset.") and r.key.split(".")[1] in covered)
        ]
        optional = [r for r in results if r.status == "fehlgeschlagen" and r.optional]
        stale = [r for r in results if r.status == "veraltet"]
        if missing:
            raise RuntimeError(f"Pflichtreihen fehlen: {', '.join(missing[:10])}")
        parts = [f"{len(results)} Reihen"]
        if optional or stale:
            parts.append(f"{len(optional)} optionale fehlgeschlagen, {len(stale)} aus dem Cache")
            run.notes["data"] = data_notes(optional, stale, config)
            return ("Warnung: " if stale else "Hinweis: ") + "; ".join(parts)
        return "; ".join(parts)

    def step_validate() -> str:
        report = run_validation(config, paths, confirmed=read_confirmed_prices(paths))
        report.write(paths.reports)
        write_suspicious(paths, report.suspicious)
        errors, warnings = report.count("Fehler"), report.count("Warnung")
        text = f"{errors} Fehler, {warnings} Warnungen, {report.count('Hinweis')} Hinweise"
        if stop := [x for x in report.suspicious if x.blocking]:
            names = {k: a.name for k, a in config.universe.assets.items()}
            shown = "; ".join(f"{names[x.asset]} {x.month}: {pct(x.value, 0, True)}" for x in stop)
            raise SuspiciousPriceError(
                f"Auffällige Kurse, bitte erst prüfen: {shown}. Ohne Bestätigung entsteht keine "
                "neue Empfehlung. Bestätigen oder berichtigen lässt sich das auf der Seite „Daten“."
            )
        if errors:
            raise RuntimeError(text)
        return ("Hinweis: " if warnings else "") + text

    def step_regime() -> str:
        result = load_and_run(config, paths, "1960-01", asof)
        ready.method_a = result
        write_a(config, paths, result, None)
        cmp = method_b.run_comparison(config, PitStore(paths.pit), result.dates, result)
        ready.comparison = cmp
        method_b.write_report(config, paths, cmp)
        when = cmp.b.regime.last_valid_index()
        return f"Übereinstimmung A/B {pct(cmp.agreement_rate, 0)}" + (
            f", Überzeugung {de(cmp.conviction[when], 2)}" if when is not None else ""
        )

    def step_debt() -> str:
        debt = run_debt(config, paths, asof, with_overlay=False)
        ready.debt = debt
        write_debt(config, paths, debt, asof)
        if debt.warnings:
            run.notes["debt_warnings"] = "\n".join(debt.warnings)
            count = len(debt.warnings)
            word = "Anmerkung" if count == 1 else "Anmerkungen"
            return f"Hinweis: {count} {word} zum Schuldenzyklus"
        return "ok"

    def step_recommend(config: AppConfig = config, paths: ProjectPaths = paths) -> str:
        rec = load_and_recommend(
            config, paths, asof, True, None, simulations, ready=ready, keep=True
        )
        write_recommend(config, paths, rec)
        view = recommendation_view(rec, config)
        path = view.save(snapshot_path(paths.reports, "recommend"))
        archive = paths.reports / "snapshot" / "archive" / f"recommend_{view.values['asof']}.json"
        archive.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, archive)
        failed = [k for k, ok in view.values["checks"][rec.main].items() if not ok]
        if failed:
            return "Warnung: Prüfungen verletzt: " + ", ".join(failed)
        if rec.notes:
            return "Warnung: " + " ".join(rec.notes)
        return f"Stichtag {rec.asof:%d.%m.%Y}" + (
            "" if rec.trades is None else f"; {rec.trades.message.split(':')[0]}"
        )

    def step_others() -> str:
        """Empfehlung und Bericht der übrigen Mandate aus denselben Daten (E-197)."""
        done, skipped, failed = [], [], []
        for key, name in others.items():
            place = replace(paths, mandate=key)
            if read_commercial(place) != read_commercial(paths):
                skipped.append(f"{name} (andere Art der Nutzung, bitte einzeln laden)")
                continue
            place.reports.mkdir(parents=True, exist_ok=True)
            for pattern in SHARED_REPORTS:
                for file in paths.reports.glob(pattern):
                    shutil.copyfile(file, place.reports / file.name)
            try:  # ein Fehler in einem Mandat hält die übrigen nicht auf
                own = apply_settings(load_config(paths.config), place)
                message = step_recommend(own, place)
                write_monthly_report(own, place, run)
            except Exception as exc:
                failed.append(f"{name} ({exc})")
            else:
                done.append(name + (" (Warnung)" if message.startswith("Warnung") else ""))
        text = "Gerechnet: " + (", ".join(done) or "keines")
        if skipped:
            text += "; nicht gerechnet: " + ", ".join(skipped)
        if failed:
            return f"Warnung: {text}; gescheitert: " + ", ".join(failed)
        return ("Hinweis: " if skipped else "") + text

    def step_backtest() -> str:
        from navigator.backtest.run import load_inputs, run_backtest
        from navigator.backtest.run import write_report as write_bt
        from navigator.reporting.views import backtest_view

        result = run_backtest(config, load_inputs(config, paths, asof))
        write_bt(config, paths, result)
        backtest_view(result, config).save(snapshot_path(paths.reports, "backtest"))
        return f"Placebo-p-Wert {de(result.placebo_p, 3)}"

    def write_report() -> str:
        write_monthly_report(config, paths, run)
        return "geschrieben"

    if not run.run("Datenabruf", step_update):
        # ohne frische Daten keine Aussage: übrige Schritte entfallen (Regel 10)
        for name in ("Validierung", "Regime", "Schuldenzyklus", "Empfehlung"):
            run.steps.append(Step(name, "übersprungen", 0.0, "wegen: Datenabruf"))
    else:
        run.run("Validierung", step_validate)
        run.run("Regime", step_regime, needs=["Validierung"])
        run.run("Schuldenzyklus", step_debt, needs=["Validierung"])
        run.run("Empfehlung", step_recommend, needs=["Regime"])
        if with_backtest:
            run.run("Backtest", step_backtest, needs=["Regime"])
    run.run("Monatsbericht", lambda: write_report())
    if others:
        run.run("Weitere Mandate", step_others, needs=["Empfehlung"])
    write_run(
        paths.runs,
        "monthly",
        config.config_hash,
        {"demo": paths.demo, "steps": {s.name: s.status for s in run.steps}},
    )
    run.report(finished=True)
    return run


COUNTRIES = {
    "US": "USA",
    "DE": "Deutschland",
    "FR": "Frankreich",
    "IT": "Italien",
    "JP": "Japan",
    "GB": "Großbritannien",
    "CN": "China",
}


class SuspiciousPriceError(RuntimeError):
    """Ein Kurs ist so auffällig, dass ihn erst der Nutzer bestätigen muss (E-163)."""


SOURCE_NAMES = {
    "bis": "BIS",
    "imf": "IMF",
    "fred": "FRED",
    "ecb": "EZB",
    "oecd": "OECD",
    "eurostat": "Eurostat",
    "bundesbank": "Bundesbank",
    "yfinance": "Yahoo",
    "tiingo": "Tiingo",
    "static": "eigene Datei",
}


def series_name(key: str, config: AppConfig | None) -> str:
    """Verständlicher Name einer Datenreihe statt ihres internen Schlüssels."""
    kind, _, rest = key.partition(".")
    first = rest.split(".")[0]
    if config is not None and kind == "asset" and first in config.universe.assets:
        return config.universe.assets[first].name
    if config is not None and kind == "indicator" and first in config.indicators.indicators:
        return config.indicators.indicators[first].name
    if kind == "debt":
        return f"Schuldendaten {COUNTRIES.get(first, '')}".strip()
    return key


def data_notes(
    failed: list[FetchResult], stale: list[FetchResult], config: AppConfig | None = None
) -> str:
    """Ausgefallene und veraltete Reihen als Aufzählung, gezählt je Quelle."""
    lines = []
    if failed:
        # Meldung beginnt mit dem Namen der ersten versuchten Quelle („imf: …“)
        counts = Counter(
            "ohne nutzbare Quelle"
            if r.message.startswith("keine nutzbare Quelle")
            else r.message.split(":")[0].split("#")[0]
            for r in failed
        )
        by_source = ", ".join(
            f"{SOURCE_NAMES.get(name, name)} {n}" for name, n in counts.most_common()
        )
        lines.append(
            f"- Ohne Daten, für die Hauptempfehlung nicht nötig: {len(failed)} Reihen ({by_source})"
        )
    if stale:
        shown = ", ".join(f"{series_name(r.key, config)} (bis {r.last_obs})" for r in stale[:15])
        more = f" und {len(stale) - 15} weitere" if len(stale) > 15 else ""
        lines.append(f"- Abruf gescheitert, letzter gespeicherter Stand verwendet: {shown}{more}")
    return "\n".join(lines)


def _load_view(reports: Path, name: str) -> View | None:
    path = snapshot_path(reports, name)
    return load_view(path)


def previous_snapshot(reports: Path, asof: str) -> View | None:
    """Archivierte Empfehlung des letzten früheren Stichtags."""
    folder = reports / "snapshot" / "archive"
    if not folder.exists():
        return None
    older = sorted(p for p in folder.glob("recommend_*.json") if p.stem.split("_", 1)[1] < asof)
    if not older:
        return None
    view = load_view(older[-1])  # aus einer früheren Kette wäre der Vergleich irreführend
    return view if view is not None and view.current else None


def _remember_run(paths: ProjectPaths, run: MonthlyRun) -> None:
    """Merkt sich Ablauf und Hinweise, damit ein neu geschriebener Bericht sie behält."""
    state = {"steps": [asdict(s) for s in run.steps], "notes": run.notes}
    path = snapshot_path(paths.reports, "run")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, json.dumps(state, ensure_ascii=False))


def _last_run(paths: ProjectPaths) -> MonthlyRun | None:
    path = snapshot_path(paths.reports, "run")
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        return MonthlyRun([Step(**s) for s in state["steps"]], dict(state["notes"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def profile_warning(
    config: AppConfig, paths: ProjectPaths, answers: Answers, own_loss: float = 0.0
) -> str:
    """Passt das gewählte Profil zu den Angaben? Sonst eine Warnung (E-208)."""
    history = profile_statistics_table(load_view(snapshot_path(paths.reports, "backtest")))
    inputs = RecommendInputs.load(inputs_folder(paths))
    today = {} if inputs is None else profile_losses(config, inputs.returns, month_end(None))
    chosen = config.base.profile
    if own_loss == own_loss:  # Ziel samt behaltener Fonds
        today[chosen] = max(own_loss, today.get(chosen, 0.0))
    return over_limit(config, history, chosen, answers, today)


def answers_text(config: AppConfig, paths: ProjectPaths, own_loss: float = 0.0) -> str:
    """Worauf die Wahl des Profils beruht, für die Unterlagen des Anlegers (E-195)."""
    answers = read_answers(paths)
    if answers is None:
        return "Profilfragen (Rückgang, Rendite, Anlagedauer): noch nicht beantwortet."
    profiles = config.base.profiles
    day = pd.Timestamp(answers.day)
    text = (
        f"Angaben zum Profil vom {day:%d.%m.%Y}: Rückgang bis {answers.loss} % tragbar, "
        f"Renditewunsch {de(answers.wanted, 1)} % pro Jahr vor Steuern und Inflation, "
        f"{answers.years} Jahre Zeit. "
    )
    warning = profile_warning(config, paths, answers, own_loss)
    if answers.proposal not in profiles:
        return text + "Dazu passte kein Profil." + ("" if not warning else f" {warning}")
    return text + (
        f"Vorschlag: {profiles[answers.proposal].label}; "
        f"gewählt: {config.base.chosen_profile.label}." + ("" if not warning else f" {warning}")
    )


def governance_section(view: View, config: AppConfig, variant: str) -> list[str]:
    """Risiko je Gruppe und Einhaltung der Quoten, für Anlageausschuss oder Gremium (E-160)."""
    lines = [
        "",
        "## Risiko und Vorgaben",
        "",
        markdown_table(group_risk(view, config, variant), "{:.1f}"),
        "Risiko % = Anteil der Gruppe an der geschätzten Schwankung des ganzen Portfolios. "
        "Ungesicherte Fremdwährung: "
        f"{pct(foreign_share(view.tables['targets'][variant], config))}.",
        "",
    ]
    quotas = quota_table(view.tables["targets"][variant], config)
    if quotas.empty:
        return [*lines, "Quoten: keine festgelegt (möglich unter „Mein Profil“).", ""]
    return [*lines, markdown_table(quotas.set_index("Quote"), "{:.1f}")]


def write_monthly_report(config: AppConfig, paths: ProjectPaths, run: MonthlyRun | None) -> Path:
    """Monatsbericht aus den Schnappschüssen (auch ohne Lauf: ``navigator report``).

    Ohne Lauf gelten Ablauf und Hinweise des letzten Laufs weiter.
    """
    paths.reports.mkdir(parents=True, exist_ok=True)
    if run is None:
        run = _last_run(paths)
    else:
        _remember_run(paths, run)
    lines = ["# Monatsbericht Allokations-Navigator", ""]
    if paths.demo:
        lines += ["> **DEMO-DATEN.** Synthetische Reihen; keine Aussage über Märkte.", ""]
    if mandate := active_name(paths):
        lines += [f"**Mandat:** {mandate}", ""]
    lines += [f"Erstellt: {utc_now():%d.%m.%Y %H:%M} UTC", ""]
    path = snapshot_path(paths.reports, "recommend")
    asof = "unbekannt"
    fresh = run is None or run.succeeded("Empfehlung")
    view = load_view(path)
    if view is None or not view.current:
        lines += [
            "## Empfehlung",
            "",
            "Keine aktuelle Empfehlung vorhanden. Bitte den Lauf wiederholen "
            "(Knopf „Neue Daten laden“).",
            "",
        ]
    else:
        asof = str(view.values["asof"])
        stamp = pd.Timestamp(asof)
        currency = str(view.values["base_currency"])
        variant = main_variant(config, view.values["checks"])
        if not fresh:
            lines += [
                f"> **VERALTET.** Die Empfehlung konnte in diesem Lauf nicht neu berechnet werden. "
                f"Die folgenden Zahlen gelten für den Stichtag {stamp:%d.%m.%Y}.",
                "",
            ]
        situation = view.values.get("situations", {}).get(variant, view.values["situation"])
        lines += [
            f"**Stichtag:** {stamp:%d.%m.%Y} · **Anlegerprofil:** {view.values['profile_text']} "
            f"({view.values['profile_mix']}) · **Makro-Einfluss:** "
            f"{variant_level(config, variant)}",
            "",
        ]
        if view.values["profile_text"] != profile_text(config):
            lines += [
                f"> **Achtung:** Eingestellt ist inzwischen das Profil {profile_text(config)}. "
                "Die Zahlen unten gelten noch für das oben genannte.",
                "",
            ]
        if view.values["notes"]:
            notes = " ".join(view.values["notes"])
            lines += [f"> **Daten nicht vollständig aktuell.** {notes}", ""]
        lines += ["## Lage", "", str(situation), ""]
        lines += [evidence_text(_load_view(paths.reports, "backtest"), config, variant), ""]
        table = bundle_table(allocation_table(view, variant), config).set_index("Klasse")
        previous = previous_snapshot(paths.reports, asof)
        if previous is not None and f"detail:{variant}" in previous.tables:
            before = previous.tables[f"detail:{variant}"].set_index("Klasse")["Ziel"] * 100
            table.insert(1, "Vormonat %", before.reindex(table.index))
            table.insert(2, "Änderung Pp.", table["Ziel %"] - table["Vormonat %"])
        if variant == BASE_ONLY:  # ohne Anpassung gibt es nichts zu vergleichen
            table = table.drop(columns=["Basis %", "Abweichung Pp.", "Ampel"])
        isins = {
            config.universe.assets[k].name if k in config.universe.assets else WORLD_NAME: v
            for k, v in example_isins(config).items()
        }
        table.insert(
            len(table.columns) - 1, "Beispiel (ISIN)", [isins.get(n, "–") for n in table.index]
        )
        failed = [k for k, ok in view.values["checks"][variant].items() if not ok]
        first = len(lines)  # Aufträge stehen im Bericht vor der Gewichtung (E-220)
        lines += [
            f"## Empfohlene Gewichtung zum Stichtag {stamp:%d.%m.%Y}",
            "",
            f"Variante: {variant_label(variant)}, Basiswährung {currency}. Das Tool setzt eine "
            "Methode um; es ist keine Anlageberatung.",
            "",
            markdown_table(table, "{:.1f}"),
            f"Geschätzte Volatilität {pct(view.values['volatility'][variant])} pro Jahr · "
            f"Tracking Error {pct(view.values['tracking_error'][variant], 2)} · Prüfungen "
            + ("eingehalten" if not failed else "VERLETZT: " + ", ".join(failed)),
            "",
        ]
        lines += [f"- {n}" for n in view.values["target_notes"][variant]]
        lines += governance_section(view, config, variant)
        own_loss = 0.0
        orders_at = len(lines)
        lines += ["## Umschichtung", ""]
        if paths.portfolio.exists():
            weights = view.tables["targets"][variant]
            try:
                held = read_portfolio(paths.portfolio, config)
                stop = orders_blocked(config, paths, view.values["checks"][variant], view.values)
                if not stop and (old := outdated_values(held, config, stamp)):
                    stop = (
                        f"Keine Auftragsliste: {old} Bitte in der Übersicht unter „Mein Portfolio“ "
                        "die heutigen Werte eintragen."
                    )
                inputs = RecommendInputs.load(inputs_folder(paths))
                risk = (
                    None
                    if inputs is None or inputs.currency != config.currency.base
                    else holding_risk(
                        held.weights,
                        weights,
                        inputs.returns[inputs.returns.index <= stamp],
                        config,
                        loss_limit(paths),
                    )
                )
                own_loss = 0.0 if risk is None else risk.target_loss
                if held.stamp is not None:
                    lines += [f"Stand der Portfoliowerte: {held.stamp.day:%d.%m.%Y}.", ""]
                if stop:
                    lines += [f"**{stop}**", ""]
                else:
                    plan = trade_plan(held, weights, config, stamp, risk)
                    with contextlib.suppress(PositionsError):
                        name_own_funds(plan.table, read_positions(paths.positions, config), config)
                    lines += trades_markdown(plan, currency)
            except ValueError as exc:
                lines += [f"**Portfolio nicht lesbar:** {exc}", ""]
        else:
            lines += [
                f"Kein Portfolio hinterlegt. Im Dashboard unter „Mein Portfolio“ eintragen oder "
                f"als `{paths.portfolio.name}` ablegen; dann steht hier, was zu tun ist.",
                "",
            ]
        orders = lines[orders_at:]
        middle = [*lines[first:orders_at], "", answers_text(config, paths, own_loss), ""]
        lines[first:] = [*orders, *middle]
        lines += result_lines(config, paths)
        probs = (
            view.tables["probs"]
            .assign(a=variant_probabilities(view, variant))
            .rename(columns={"a": "Methode A %", "b": "Methode B %"})
        )
        lines += [
            "## Regime",
            "",
            markdown_table((probs * 100).rename_axis("Umfeld"), "{:.0f}"),
            confirmed_text(view),
            "",
            strength_text(view, variant),
            "",
        ]
    debt = paths.reports / "debt_history.csv"
    if debt.exists() and debt.stat().st_size > 0:
        frame = pd.read_csv(debt, parse_dates=["date"])
        last = shown_phases(frame, config)
        manual = {c: e.get("phase", "") for c, e in config.debt_cycle.assessments.items()}
        last["Einschätzung nach Dalio"] = [manual.get(str(c)) or "" for c in last.index]
        last = last.rename(
            columns={"score": "Score", "components": "Bestandteile", "phase": "gemessen"}
        )
        last.index = pd.Index([COUNTRIES.get(str(c), str(c)) for c in last.index])
        lines += ["## Schuldenzyklus", "", markdown_table(last.rename_axis("Land"), "{:.1f}")]
    if run is not None and run.notes.get("debt_warnings"):
        lines += [f"- {w}" for w in run.notes["debt_warnings"].splitlines()] + [""]
    if run is not None and run.notes.get("data"):
        lines += ["## Datenqualität", "", run.notes["data"], ""]
    if run is not None:
        rows = [
            {
                "Schritt": s.name,
                "Status": s.status,
                "Dauer s": round(s.seconds),
                "Hinweis": s.message,
            }
            for s in run.steps
        ]
        lines += ["## Ablauf", "", markdown_table(pd.DataFrame(rows).set_index("Schritt"))]
    lines += [
        "Einzelheiten zu Daten, Umfeld, Schuldenzyklus und Rechenweg stehen in der Anwendung auf "
        "den gleichnamigen Seiten. Drucken oder als PDF speichern: im Browser Strg + P.",
        "",
    ]
    text = "\n".join(lines)
    md = paths.reports / "monthly_latest.md"
    md.write_text(text, encoding="utf-8")
    (paths.reports / "monthly_latest.html").write_text(
        render_html(text, "Monatsbericht"), encoding="utf-8"
    )
    if run is not None and fresh and asof != "unbekannt":
        archive = paths.reports / "monthly" / f"{asof}.md"
        archive.parent.mkdir(parents=True, exist_ok=True)
        archive.write_text(text, encoding="utf-8")
    return md
