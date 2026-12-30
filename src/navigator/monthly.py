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
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pandas as pd

from navigator.allocation.base import WORLD_NAME
from navigator.allocation.holding import holding_risk
from navigator.allocation.portfolio import example_isins, read_portfolio, trade_plan
from navigator.allocation.quotas import foreign_share, quota_table
from navigator.allocation.recommend import (
    BASE_ONLY,
    Precomputed,
    RecommendInputs,
    inputs_folder,
    main_variant,
    month_end,
    trades_markdown,
    variant_label,
)
from navigator.config import AppConfig
from navigator.data.own import OwnFileError, missing_own, own_or_excluded
from navigator.data.pipeline import FetchResult, NoConnectionError
from navigator.data.validate import Suspicious, markdown_table
from navigator.formatting import de, pct
from navigator.paths import ProjectPaths, write_atomic
from navigator.reporting.html import render_html
from navigator.reporting.views import (
    View,
    allocation_table,
    bundle_table,
    confirmed_text,
    evidence_text,
    group_risk,
    load_view,
    shown_phases,
    snapshot_path,
    strength_text,
    variant_probabilities,
)
from navigator.runlog import utc_now, write_run
from navigator.settings import (
    implementation_chosen,
    level_chosen,
    profile_chosen,
    profile_text,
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
            run.notes["data"] = data_notes(optional, stale)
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
            return f"Hinweis: {len(debt.warnings)} Anmerkungen zum Schuldenzyklus"
        return "ok"

    def step_recommend() -> str:
        portfolio = read_portfolio(paths.portfolio, config) if paths.portfolio.exists() else None
        rec = load_and_recommend(
            config, paths, asof, True, portfolio, simulations, ready=ready, keep=True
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

    def step_backtest() -> str:
        from navigator.backtest.run import load_inputs, run_backtest
        from navigator.backtest.run import write_report as write_bt
        from navigator.reporting.views import backtest_view

        result = run_backtest(config, load_inputs(config, paths, asof))
        write_bt(config, paths, result)
        backtest_view(result, config).save(snapshot_path(paths.reports, "backtest"))
        return f"Placebo-p-Wert {de(result.placebo_p, 3)}"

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
    run.run("Monatsbericht", lambda: str(write_monthly_report(config, paths, run)))
    write_run(
        paths.runs,
        "monthly",
        config.config_hash,
        {"demo": paths.demo, "steps": {s.name: s.status for s in run.steps}},
    )
    run.report(finished=True)
    return run


class SuspiciousPriceError(RuntimeError):
    """Ein Kurs ist so auffällig, dass ihn erst der Nutzer bestätigen muss (E-163)."""


def suspicious_file(paths: ProjectPaths) -> Path:
    """Auffällige Kurse des letzten Laufs, für die Oberfläche."""
    return paths.reports / "auffaellige_kurse.json"


def write_suspicious(paths: ProjectPaths, found: list[Suspicious]) -> None:
    """Speichert die auffälligen Kurse des Laufs (auch eine leere Liste)."""
    paths.reports.mkdir(parents=True, exist_ok=True)
    write_atomic(suspicious_file(paths), json.dumps([asdict(x) for x in found]))


def suspicious_unreadable(paths: ProjectPaths) -> bool:
    """Ist die Liste der auffälligen Kurse vorhanden, aber beschädigt?"""
    path = suspicious_file(paths)
    if not path.exists():
        return False
    try:
        return not all(Suspicious(**x) for x in json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return True


def open_suspicious(config: AppConfig, paths: ProjectPaths) -> list[Suspicious]:
    """Auffällige Kurse, die noch niemand bestätigt hat; ausgeschlossene Klassen zählen nicht."""
    try:
        rows = json.loads(suspicious_file(paths).read_text(encoding="utf-8"))
        found = [Suspicious(**x) for x in rows]
    except (OSError, ValueError, TypeError):
        return []
    done = read_confirmed_prices(paths)
    return [x for x in found if x.key not in done and x.asset not in config.base.exclude]


def data_notes(failed: list[FetchResult], stale: list[FetchResult]) -> str:
    """Ausgefallene und veraltete Reihen als Aufzählung, gezählt je Quelle."""
    lines = []
    if failed:
        # Meldung beginnt mit dem Namen der ersten versuchten Quelle („imf: …“)
        counts = Counter(r.message.split(":")[0].split("#")[0] for r in failed)
        by_source = ", ".join(f"{name} {n}" for name, n in counts.most_common())
        lines.append(
            f"- Ohne Daten, für die Hauptempfehlung nicht nötig: {len(failed)} Reihen ({by_source})"
        )
    if stale:
        shown = ", ".join(f"{r.key} (bis {r.last_obs})" for r in stale[:15])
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
            "(`navigator monthly`).",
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
        lines += ["## Umschichtung", ""]
        if paths.portfolio.exists() and failed:
            lines += [
                f"**Keine Auftragsliste:** Prüfung verletzt ({', '.join(failed)}). Bitte Profil "
                "und "
                "Quoten ändern oder den Lauf wiederholen.",
                "",
            ]
        elif paths.portfolio.exists():
            weights = view.tables["targets"][variant]
            if not (
                profile_chosen(paths)
                and implementation_chosen(paths)
                and level_chosen(config, paths)
            ):
                lines += [
                    "Profil, Umsetzung oder Makro-Einfluss sind noch nicht gewählt; gerechnet "
                    "ist mit der "
                    "Voreinstellung. Bitte vor dem Handeln in der Übersicht festlegen.",
                    "",
                ]
            try:
                held = read_portfolio(paths.portfolio, config)
                if held.stamp is not None:
                    old = held.stamp.day < stamp
                    lines += [
                        f"Stand der Portfoliowerte: {held.stamp.day:%d.%m.%Y}."
                        + (
                            " **Älter als der Stichtag:** Bitte vor dem Handeln aktuelle Werte "
                            "eintragen; die Aufträge unten können falsch sein."
                            if old
                            else ""
                        ),
                        "",
                    ]
                inputs = RecommendInputs.load(inputs_folder(paths))
                risk = (
                    None
                    if inputs is None or inputs.currency != config.currency.base
                    else holding_risk(
                        held.weights,
                        weights,
                        inputs.returns[inputs.returns.index <= stamp],
                        config,
                    )
                )
                plan = trade_plan(held, weights, config, stamp, risk)
                lines += trades_markdown(plan, currency)
            except ValueError as exc:
                lines += [f"**Portfolio nicht lesbar:** {exc}", ""]
        else:
            lines += [
                f"Kein Portfolio hinterlegt. Im Dashboard unter „Mein Portfolio“ eintragen oder "
                f"als `{paths.portfolio.name}` ablegen; dann steht hier, was zu tun ist.",
                "",
            ]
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
        last["manuell"] = [manual.get(str(c)) or "" for c in last.index]
        last = last.rename(
            columns={"score": "Score", "components": "Bestandteile", "phase": "gemessen"}
        )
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
        "Details: `validation_latest.md`, `regime_a_latest.md`, `regime_b_latest.md`, "
        "`debt_latest.md`, `recommend_latest.md`; interaktiv: `navigator dashboard`.",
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
