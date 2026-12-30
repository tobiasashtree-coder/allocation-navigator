"""Daten für das Dashboard: Schnappschüsse der Kommandozeile und Szenarien.

Alle Zahlen kommen aus dem Paket; das Dashboard rechnet nichts selbst.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

import pandas as pd

from navigator.allocation.base import (
    WORLD,
    WORLD_NAME,
    bundle_world,
    position_count,
    profile_base,
    world_members,
)
from navigator.allocation.flows import FlowPlan, flow_plan
from navigator.allocation.holding import holding_risk
from navigator.allocation.portfolio import (
    RESERVE,
    RESERVE_NAME,
    TradePlan,
    holdings,
    parse_number,
    partly_executed,
    portfolio_from_values,
    quarter_key,
    read_portfolio,
    record_trades,
    roll_forward,
    trade_plan,
    write_portfolio,
    write_stamp,
)
from navigator.allocation.quotas import CURRENCY, group_names
from navigator.config import QUADRANTS, AppConfig, load_config
from navigator.data.pipeline import make_cache
from navigator.formatting import de, pct
from navigator.mandates import mandates, with_active
from navigator.orders import orders_blocked, outdated_values, result_matches
from navigator.paths import ProjectPaths, project_paths
from navigator.positions import (
    Position,
    PositionsError,
    follow,
    name_own_funds,
    read_positions,
    totals,
    write_positions,
)
from navigator.reporting.views import View, load_view, recommendation_view, snapshot_path
from navigator.settings import (
    EQUITY_SPLITS,
    apply_settings,
    level_variant,
    loss_limit,
    profile_text,
    save_at_once,
    save_level,
    save_profile,
    with_choice,
    without_private_sources,
)
from navigator.track import TrackError, read_track, record

BASES = {"risk_parity": "Risikoparität", "equal_weight": "Gleichgewichtung"}


log = logging.getLogger(__name__)


@dataclass
class Context:
    """Konfiguration, Pfade und geladene Ergebnisse."""

    config: AppConfig
    paths: ProjectPaths

    @property
    def demo(self) -> bool:
        return self.paths.demo

    def view(self, name: str) -> View | None:
        path = snapshot_path(self.paths.reports, name)
        return load_view(path)

    def csv(self, name: str, **kwargs: object) -> pd.DataFrame | None:
        path = self.paths.reports / name
        if not path.exists() or path.stat().st_size == 0:
            return None
        return pd.read_csv(path, **kwargs)

    def markdown(self, name: str) -> str | None:
        path = self.paths.reports / name
        return path.read_text(encoding="utf-8") if path.exists() else None


def portfolio_frame(ctx: Context) -> tuple[pd.DataFrame, str | None]:
    """Eingabetabelle „Mein Portfolio“ (alle Klassen) und gegebenenfalls eine Fehlermeldung."""
    assets = ctx.config.universe.enabled_assets()
    values = dict.fromkeys(assets, 0.0)
    error, held, reserve = None, pd.Series(dtype="float64"), 0.0
    if ctx.paths.portfolio.exists():
        try:
            portfolio = read_portfolio(ctx.paths.portfolio, ctx.config)
            scale, reserve = portfolio.scale, portfolio.reserve
            values |= {str(k): float(v) * scale for k, v in portfolio.weights.items()}
            held = holdings(portfolio, ctx.config) * scale
        except ValueError as exc:
            error = str(exc)
    names = {k: a.name for k, a in ctx.config.universe.assets.items()}
    names |= {WORLD: WORLD_NAME, RESERVE: RESERVE_NAME}
    if world_members(ctx.config):  # ein Weltfonds ersetzt die Zeilen der Regionen
        bundled = bundle_world(pd.Series(values), ctx.config)
        values = {WORLD: float(bundled[WORLD])} | {k: values[k] for k in values if k in bundled}
    else:
        # Der Weltfonds bleibt eine eigene Zeile; die Regionen zeigen nur direkt gehaltene Fonds
        values = {WORLD: 0.0} | values | {str(k): float(v) for k, v in held.items()}
    values[RESERVE] = reserve
    frame = pd.DataFrame(
        {"Klasse": [names[k] for k in values], "Betrag": [round(v, 6) for v in values.values()]},
        index=pd.Index(list(values), name="asset"),
    )
    return frame, error


def note_value(ctx: Context, flow: float = 0.0) -> None:
    """Merkt sich den Wert des Portfolios im Verlauf (E-210); nur bei Beträgen."""
    portfolio, rec = read_portfolio(ctx.paths.portfolio, ctx.config), ctx.view("recommend")
    if portfolio.total is None:
        return
    basis = {}
    if rec is not None and rec.current:
        weights = rec.tables["targets"]["base"].dropna()
        basis = {str(k): float(v) for k, v in weights.items() if v > 0}
    currency = ctx.config.currency.base
    record(ctx.paths.track, today(), portfolio.total, currency, flow, basis)


def last_stand(ctx: Context) -> str:
    """Datum des jüngsten Eintrags im Verlauf (TT.MM.JJJJ) oder leer."""
    try:
        entries = read_track(ctx.paths.track)
    except TrackError:
        return ""
    if not entries or entries[-1].currency != ctx.config.currency.base:
        return ""
    return f"{pd.Timestamp(entries[-1].day):%d.%m.%Y}"


def save_portfolio(ctx: Context, frame: pd.DataFrame, flow: float = 0.0) -> None:
    """Speichert die Eingabetabelle als ``portfolio.csv``; ``flow`` = Zahlung seit dem Stand."""
    values = {str(k): float(v) for k, v in frame["Betrag"].fillna(0.0).astype(float).items()}
    # Prüft, dass außer der Notreserve etwas eingetragen ist
    portfolio_from_values({k: v for k, v in values.items() if k != RESERVE})
    write_portfolio(ctx.paths.portfolio, values, ctx.config)
    follow_positions(ctx, values)
    write_stamp(ctx.paths.portfolio, today(), ctx.config.currency.base)
    note_value(ctx, flow)
    refresh_report(ctx)


def today() -> pd.Timestamp:
    """Heutiges Datum auf diesem Rechner."""
    return pd.Timestamp(datetime.now().date())


@dataclass(frozen=True)
class StaleValues:
    """Eingetragene Beträge, mit denen noch keine Auftragsliste möglich ist (E-169)."""

    text: str
    rate: float | None = None  # Einheiten der neuen Währung je Einheit der alten
    months: int = 0  # so viele Monate lassen sich fortschreiben
    currency_ok: bool = True


def stale_values(ctx: Context, rec: View) -> StaleValues | None:
    """Sind die Beträge älter als der Stichtag oder in einer anderen Währung?"""
    if not ctx.paths.portfolio.exists():
        return None
    try:
        portfolio = read_portfolio(ctx.paths.portfolio, ctx.config)
    except ValueError:
        return None  # die Meldung dazu steht schon beim Portfolio
    stamp, asof = portfolio.stamp, pd.Timestamp(str(rec.values["asof"]))
    text = outdated_values(portfolio, ctx.config, asof)
    if stamp is None or not text:
        return None
    base = ctx.config.currency.base
    if portfolio.total is not None and stamp.currency and stamp.currency != base:
        rate = exchange_rate(ctx, stamp.currency, base)
        return StaleValues(text, rate, currency_ok=False)
    months = (asof.year - stamp.day.year) * 12 + asof.month - stamp.day.month
    return StaleValues(text, None, months)


def exchange_rate(ctx: Context, old: str, new: str) -> float | None:
    """Letzter Monatsendkurs: Einheiten von ``new`` je Einheit von ``old``."""
    from navigator.data.fx import build_fx_rates
    from navigator.data.pipeline import make_cache, make_providers
    from navigator.data.universe import SeriesLoader

    loader = SeriesLoader(make_cache(ctx.config, ctx.paths), make_providers(ctx.config, ctx.paths))
    rates = build_fx_rates(ctx.config.currency, loader.series, None)
    if not (rates.has(old) and rates.has(new)):
        return None
    series = rates.rate(old, new)
    return None if series.empty else float(series.iloc[-1])


def refresh_values(ctx: Context, rec: View, stale: StaleValues, keep: bool = False) -> None:
    """Rechnet Beträge um oder schreibt sie fort; ``keep`` bestätigt sie unverändert."""
    from navigator.allocation.recommend import RecommendInputs, inputs_folder

    portfolio = read_portfolio(ctx.paths.portfolio, ctx.config)
    values, reserve = holdings(portfolio, ctx.config) * portfolio.scale, portfolio.reserve
    day = portfolio.stamp.day if portfolio.stamp is not None else today()
    if keep:
        day = today()
    elif stale.rate is not None:
        values, reserve = values * stale.rate, reserve * stale.rate
    else:
        inputs = RecommendInputs.load(inputs_folder(ctx.paths))
        asof = pd.Timestamp(str(rec.values["asof"]))
        if inputs is None:
            raise ValueError("Es fehlen die Renditen des letzten Laufs. Bitte neue Daten laden.")
        returns = inputs.returns[inputs.returns.index <= asof]
        mix = pd.Series(ctx.config.base.equity_mix, dtype="float64")
        if set(mix.index) <= set(returns.columns):  # Rendite des Weltfonds aus den Regionen
            returns = returns.assign(**{WORLD: returns[mix.index].mul(mix / mix.sum()).sum(axis=1)})
        values = roll_forward(values, returns, day)
        if portfolio.total is None:
            values = values / values.sum() * portfolio.scale
        day = asof
    write_values(ctx, values, reserve)
    write_stamp(ctx.paths.portfolio, day, ctx.config.currency.base)
    if keep or stale.rate is not None:  # fortgeschriebene Werte sind nur geschätzt
        note_value(ctx)
    refresh_report(ctx)


def write_values(ctx: Context, values: pd.Series, reserve: float) -> None:
    """Schreibt das Portfolio samt Notreserve."""
    table = {str(k): float(v) for k, v in values.items()} | {RESERVE: reserve}
    write_portfolio(ctx.paths.portfolio, table, ctx.config)
    follow_positions(ctx, table)


def saved_positions(ctx: Context) -> list[Position]:
    """Einzelne Positionen; leer ohne oder bei beschädigter Liste."""
    try:
        return read_positions(ctx.paths.positions, ctx.config)
    except PositionsError as exc:
        log.warning("%s", exc)
        return []


def follow_positions(ctx: Context, values: dict[str, float]) -> None:
    """Gleicht die Positionsliste an neue Summen je Klasse an, wenn es eine gibt (E-219)."""
    if positions := saved_positions(ctx):
        write_positions(ctx.paths.positions, follow(positions, values, ctx.config), ctx.config)


def save_positions(ctx: Context, positions: list[Position], flow: float = 0.0) -> None:
    """Speichert einzelne Positionen und daraus die Summen je Klasse."""
    sums = totals(positions)
    if not any(v > 0 for k, v in sums.items() if k != RESERVE):
        raise ValueError("Das Portfolio ist leer (Summe 0).")
    write_positions(ctx.paths.positions, positions, ctx.config)
    save_portfolio(ctx, pd.DataFrame({"Betrag": pd.Series(sums, dtype=float)}), flow)


def private_files(ctx: Context) -> list[Path]:
    """Gespeicherte Kurse aus Quellen nur für private Nutzung und daraus gerechnete Stände."""
    config = without_private_sources(ctx.config)
    cache, found = make_cache(config, ctx.paths), []
    if ctx.paths.raw.exists():
        for meta in ctx.paths.raw.rglob("*.json"):
            try:
                info = json.loads(meta.read_text(encoding="utf-8"))
                private = cache.is_blocked(str(info["provider"]), str(info["symbol"]))
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if private:
                found += [meta, meta.with_suffix(".parquet")]
    if found and ctx.paths.pit.exists():  # S&P 500 von Yahoo; eigene Tageswerte ersetzen ihn
        found += list(ctx.paths.pit.rglob("*us_equity_price*"))
    if found and ctx.paths.snapshots.exists():
        found += [p for p in ctx.paths.snapshots.iterdir() if (p / "manifest.json").exists()]
    return [p for p in found if p.exists()]


def delete_private_files(ctx: Context) -> int:
    """Löscht ``private_files``; eigene Kursdateien, Portfolio und Berichte bleiben."""
    files = private_files(ctx)
    for path in files:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
    return len(files)


def refresh_report(ctx: Context) -> None:
    """Schreibt den Monatsbericht neu, wenn sich Stufe oder Portfolio geändert haben."""
    from navigator.monthly import write_monthly_report

    if snapshot_path(ctx.paths.reports, "recommend").exists():
        write_monthly_report(ctx.config, ctx.paths, None)


def needs_recompute(ctx: Context, rec: View) -> bool:
    """Gehört das Ergebnis zu einem anderen Anlegerprofil als dem eingestellten?"""
    return not result_matches(rec.values, ctx.config)


def recompute(ctx: Context, config: AppConfig | None = None) -> None:
    """Rechnet die Empfehlung aus den Eingaben des letzten Laufs neu (gleicher Stichtag).

    Erst wenn alles gerechnet ist, werden Bericht und Schnappschuss ersetzt.
    """
    from navigator.allocation.recommend import (
        RecommendInputs,
        in_currency,
        inputs_folder,
        load_and_recommend,
        recommend_from,
        write_report,
    )

    config = config or ctx.config
    path = snapshot_path(ctx.paths.reports, "recommend")
    old = load_view(path)
    asof = None if old is None else pd.Timestamp(str(old.values["asof"]))
    inputs = RecommendInputs.load(inputs_folder(ctx.paths))
    if inputs is not None and asof is not None:
        changed = inputs.currency != config.currency.base
        if changed:
            inputs = in_currency(inputs, config, ctx.paths, asof)
        rec = recommend_from(inputs, config, asof, True)
        if changed:
            inputs.save(inputs_folder(ctx.paths))
    else:
        rec = load_and_recommend(config, ctx.paths, asof, True, keep=True)
    view = recommendation_view(rec, config)
    write_report(config, ctx.paths, rec)
    view.save(path)


def choose_profile(
    ctx: Context,
    profile: str,
    exclude: list[str],
    equity_split: str = "risiko",
    currency: str | None = None,
    quotas: dict[str, tuple[float, float]] | None = None,
) -> None:
    """Rechnet mit dem neuen Profil und speichert es erst, wenn das gelungen ist."""
    config = with_choice(ctx.config, profile, exclude, equity_split, currency, quotas)
    if snapshot_path(ctx.paths.reports, "recommend").exists():
        recompute(ctx, config)
    save_profile(ctx.config, ctx.paths, profile, exclude, equity_split, currency, quotas)
    ctx.config = config
    refresh_report(ctx)


def funds_table(ctx: Context, view: View, variant: str) -> tuple[pd.DataFrame, float | None]:
    """Beispielfonds je Klasse mit Zielgewicht; dazu die gewichteten laufenden Kosten in %."""
    weights = bundle_world(view.tables["targets"][variant].fillna(0.0), ctx.config)
    rows, cost, covered = [], 0.0, 0.0
    for asset in weights.sort_values(ascending=False).index:
        weight = float(weights[asset])
        if weight < 5e-5:
            continue
        if asset == WORLD:
            name, item = WORLD_NAME, ctx.config.base.world_fund
        else:
            spec = ctx.config.universe.assets[str(asset)]
            name, item = spec.name, spec.example
        if item is not None and item.ter is not None:
            cost, covered = cost + weight * item.ter, covered + weight
        rows.append(
            {
                "Klasse": name,
                "Ziel %": weight * 100,
                "ISIN": item.isin if item else "–",
                "Kosten % p. a.": de(item.ter, 2) if item and item.ter is not None else "–",
                "Beispiel": item.name if item else "–",
                "Hinweis": item.note if item else "",
            }
        )
    return pd.DataFrame(rows), cost / covered if covered > 0.5 else None


def quota_frame(ctx: Context) -> pd.DataFrame:
    """Eingabetabelle der Quoten: je Gruppe Mindest- und Höchstanteil in Prozent, leer = keine."""
    rows = {}
    for name in [*group_names(ctx.config), CURRENCY]:
        low, high = ctx.config.base.quotas.get(name, (0.0, 1.0))
        rows[name] = {
            "mindestens %": de(low * 100, 1).removesuffix(",0") if low > 0 else "",
            "höchstens %": de(high * 100, 1).removesuffix(",0") if high < 1 else "",
        }
    return pd.DataFrame.from_dict(rows, orient="index").rename_axis("Gruppe").reset_index()


def parse_quotas(frame: pd.DataFrame) -> dict[str, tuple[float, float]]:
    """Quoten aus der Eingabetabelle; leere Felder heißen „keine Vorgabe“."""
    out = {}
    for _, row in frame.iterrows():
        texts = [row["mindestens %"], row["höchstens %"]]
        empty = [t is None or pd.isna(t) or not str(t).strip() for t in texts]
        values = parse_amounts(
            pd.Series(["" if e else t for e, t in zip(empty, texts, strict=True)])
        )
        low = float(values.iloc[0]) / 100
        high = 1.0 if empty[1] else float(values.iloc[1]) / 100
        if low > 1 or high > 1:
            raise ValueError(f"{row['Gruppe']}: Mehr als 100 % geht nicht.")
        if low > high:
            raise ValueError(f"{row['Gruppe']}: Das Minimum liegt über dem Maximum.")
        if low > 0 or high < 1:
            out[str(row["Gruppe"])] = (low, high)
    return out


def parse_flow(text: str) -> float:
    """Ein- (positiv) oder Auszahlung (mit Minus); leer heißt null."""
    raw = text.strip().replace("−", "-")
    sign = -1.0 if raw.startswith("-") else 1.0
    return sign * float(parse_amounts(pd.Series([raw.lstrip("+-").strip()])).iloc[0])


def parse_amounts(texts: pd.Series) -> pd.Series:
    """Beträge aus Text, deutsch oder englisch geschrieben; Fehler nennen die Eingabe."""
    out = {}
    for key, text in texts.items():
        raw = "" if text is None or pd.isna(text) else str(text)
        try:
            value = parse_number(raw)
        except ValueError:
            raise ValueError(f"„{raw}“ ist keine Zahl.") from None
        if not 0 <= value < 1e15:
            raise ValueError(f"„{raw}“ ist kein gültiger Betrag.")
        out[key] = value
    return pd.Series(out, dtype="float64")


def choose_level(ctx: Context, level: str) -> None:
    """Speichert die Stufe des Makro-Einflusses und schreibt den Monatsbericht neu."""
    save_level(ctx.config, ctx.paths, level)
    ctx.config.base.outputs["main_variant"] = level_variant(ctx.config, level)
    if snapshot_path(ctx.paths.reports, "recommend").exists():
        recompute(ctx)  # auch der Empfehlungsbericht nennt die Stufe (E-196)
    refresh_report(ctx)


def action_plan(ctx: Context, rec: View, variant: str) -> TradePlan | None:
    """Umschichtungsliste zum gespeicherten Portfolio; ``None`` ohne Portfolio."""
    if not ctx.paths.portfolio.exists():
        return None
    from navigator.allocation.recommend import RecommendInputs, inputs_folder

    asof = pd.Timestamp(str(rec.values["asof"]))
    portfolio = read_portfolio(ctx.paths.portfolio, ctx.config)
    target = rec.tables["targets"][variant]
    inputs = RecommendInputs.load(inputs_folder(ctx.paths))
    risk = None
    if inputs is not None and inputs.currency == ctx.config.currency.base:
        past = inputs.returns[inputs.returns.index <= asof]
        risk = holding_risk(portfolio.weights, target, past, ctx.config, loss_limit(ctx.paths))
    plan = trade_plan(portfolio, target, ctx.config, asof, risk)
    name_own_funds(plan.table, saved_positions(ctx), ctx.config)
    return plan


def target_loss(ctx: Context, rec: View, variant: str) -> float:
    """Größter Rückgang des eigenen Ziels samt behaltener Fonds; 0, wenn nicht berechenbar."""
    try:
        plan = action_plan(ctx, rec, variant)
    except ValueError:
        return 0.0
    loss = 0.0 if plan is None or plan.risk is None else plan.risk.target_loss
    return 0.0 if loss != loss else loss


def plan_flow(
    ctx: Context, rec: View, variant: str, amount: float, together: bool = False
) -> FlowPlan:
    """Aufträge für eine geplante Ein- oder Auszahlung (E-185).

    ``together`` erledigt die fällige Umschichtung in derselben Liste (E-200).
    """
    portfolio = read_portfolio(ctx.paths.portfolio, ctx.config)
    asof = pd.Timestamp(str(rec.values["asof"])) if together else None
    plan = flow_plan(portfolio, rec.tables["targets"][variant], amount, ctx.config, asof)
    name_own_funds(plan.table, saved_positions(ctx), ctx.config)
    return plan


def confirm_flow(ctx: Context, rec: View, plan: FlowPlan, amount: float) -> None:
    """Trägt das Portfolio nach der Ein- oder Auszahlung ein."""
    portfolio = read_portfolio(ctx.paths.portfolio, ctx.config)
    total = (portfolio.total or 0.0) + amount
    write_values(ctx, (plan.table["Neu"].astype(float) * total).clip(lower=0.0), portfolio.reserve)
    write_stamp(ctx.paths.portfolio, today(), ctx.config.currency.base)
    note_value(ctx, amount)
    if plan.sold > 0:  # Verkäufe der Umschichtung zählen auf die Grenze des Quartals
        record_trades(ctx.paths.trades, pd.Timestamp(str(rec.values["asof"])), plan.sold)
        if ctx.config.base.outputs.get("at_once"):  # der einmalige Umstieg ist erledigt
            save_at_once(ctx.paths, "")
    refresh_report(ctx)


def mandate_overview(ctx: Context) -> pd.DataFrame:
    """Alle Mandate mit Profil, Stichtag und Handlungsbedarf (E-197)."""
    rows = []
    for key, name in mandates(ctx.paths).items():
        paths = replace(ctx.paths, mandate=key)
        own = Context(apply_settings(load_config(paths.config), paths), paths)
        rec = own.view("recommend")
        row = {"Mandat": name, "Profil": profile_text(own.config), "Stichtag": "–"}
        if rec is None or not rec.current:
            text = "Noch keine Empfehlung: bitte neue Daten laden."
        else:
            variant = str(own.config.base.outputs["main_variant"])
            asof = pd.Timestamp(str(rec.values["asof"]))
            row["Stichtag"] = f"{asof:%d.%m.%Y}"
            text = orders_blocked(own.config, paths, rec.values["checks"][variant], rec.values)
            if not text and not paths.portfolio.exists():
                text = "Kein Portfolio eingetragen."
            if not text:
                try:
                    held = read_portfolio(paths.portfolio, own.config)
                    text = outdated_values(held, own.config, asof)
                    plan = None if text else action_plan(own, rec, variant)
                except ValueError as exc:
                    text, plan = f"Portfolio nicht lesbar: {exc}", None
                if plan is not None:
                    text = plan.message
                    if plan.violations:
                        text = "Vorgaben verletzt. " + text
        rows.append({**row, "Was ist zu tun?": text.replace(" %", "\u00a0%")})
    return pd.DataFrame(rows)


def choose_pace(ctx: Context, rec: View, at_once: bool) -> None:
    """Umstieg in Schritten oder auf einmal; gilt für das laufende Quartal (E-178)."""
    quarter = quarter_key(pd.Timestamp(str(rec.values["asof"]))) if at_once else ""
    save_at_once(ctx.paths, quarter)
    ctx.config = ctx.config.model_copy(deep=True)
    ctx.config.base.outputs["at_once"] = quarter
    refresh_report(ctx)


def confirm_plan(ctx: Context, rec: View, plan: TradePlan, done: list[str] | None = None) -> None:
    """Übernimmt ausgeführte Aufträge: neues Portfolio, Anrechnung auf das Quartal (E-141).

    ``done`` nennt einzelne Aufträge (E-162); ohne Angabe gelten alle als ausgeführt.
    """
    portfolio = read_portfolio(ctx.paths.portfolio, ctx.config)
    held, sold = plan.table["Neu"].astype(float), plan.turnover
    if done is not None:
        held, sold = partly_executed(plan, done)
    write_values(ctx, held.clip(lower=0.0) * portfolio.scale, portfolio.reserve)
    write_stamp(ctx.paths.portfolio, today(), ctx.config.currency.base)
    if plan.at_once and done is None:  # der einmalige Umstieg ist erledigt
        save_at_once(ctx.paths, "")
    record_trades(ctx.paths.trades, pd.Timestamp(str(rec.values["asof"])), sold)
    refresh_report(ctx)


@dataclass(frozen=True)
class ImplementationFacts:
    """Was eine Umsetzung zurzeit bedeutet, ohne Makro-Anpassung."""

    count: int
    volatility: float
    largest: str
    weight: float
    em_over_us: bool  # Schwellenländer wiegen mehr als die USA


def implementation_facts(
    ctx: Context, profile: str | None = None, exclude: list[str] | None = None
) -> dict[str, ImplementationFacts]:
    """Positionen, Schwankung und größte Position je Umsetzung; leer ohne Lauf (E-147).

    Ohne Angabe gilt das gespeicherte Profil, sonst die Auswahl auf der Seite.
    """
    from navigator.allocation.recommend import RecommendInputs, current_returns, inputs_folder

    rec = ctx.view("recommend")
    inputs = RecommendInputs.load(inputs_folder(ctx.paths))
    if rec is None or inputs is None:
        return {}
    names = {k: a.name for k, a in ctx.config.universe.assets.items()} | {WORLD: WORLD_NAME}
    asof = pd.Timestamp(str(rec.values["asof"]))
    out = {}
    base = ctx.config.base
    for split in EQUITY_SPLITS:
        try:
            config = with_choice(
                ctx.config,
                base.profile if profile is None else profile,
                base.exclude if exclude is None else exclude,
                split,
            )
            known, _ = current_returns(inputs.returns, config, asof)
            chosen = profile_base(known, config)
        except ValueError:
            return {}
        held = bundle_world(chosen.weights, config)
        top = str(held.idxmax())
        out[split] = ImplementationFacts(
            position_count(chosen.weights, config),
            chosen.volatility(),
            names[top].split(" (")[0],
            float(held[top]),
            float(chosen.weights.get("equity_em", 0.0))
            > float(chosen.weights.get("equity_us", 0.0)),
        )
    return out


def todays_losses(
    ctx: Context, split: str | None = None, exclude: list[str] | None = None
) -> dict[str, float]:
    """Je Profil der größte Rückgang der heutigen Basisgewichte seit Beginn der Daten (E-208)."""
    from navigator.allocation.recommend import RecommendInputs, inputs_folder, profile_losses

    rec, inputs = ctx.view("recommend"), RecommendInputs.load(inputs_folder(ctx.paths))
    if rec is None or inputs is None:
        return {}
    asof = pd.Timestamp(str(rec.values["asof"]))
    out = profile_losses(ctx.config, inputs.returns, asof, split, exclude)
    base = ctx.config.base
    if split in (None, base.equity_split) and exclude in (None, base.exclude) and rec.current:
        # Beim eigenen Profil zählt das Ziel samt der Fonds, die behalten werden dürfen (E-214)
        own = target_loss(ctx, rec, str(base.outputs["main_variant"]))
        out[base.profile] = max(own, out.get(base.profile, 0.0))
    return out


def context_from_env() -> Context:
    """Kontext aus ``NAVIGATOR_ROOT`` und ``NAVIGATOR_DEMO`` (von ``navigator dashboard``)."""
    root = os.environ.get("NAVIGATOR_ROOT")
    demo = os.environ.get("NAVIGATOR_DEMO", "0") == "1"
    paths = with_active(project_paths(Path(root) if root else None, demo=demo))
    return Context(apply_settings(load_config(paths.config), paths), paths)


def regime_history(ctx: Context) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """Historie von Methode A (global) und Methode B samt Vergleich."""
    a = ctx.csv("regime_a_history.csv", index_col=0, parse_dates=True)
    b = ctx.csv("regime_b_history.csv", header=[0, 1], index_col=0)
    if b is not None:
        b.index = pd.to_datetime(b.index, errors="coerce")
        b = b[b.index.notna()]
    return a, b


def agreement(b_history: pd.DataFrame) -> tuple[float, pd.DataFrame]:
    """Übereinstimmungsquote und Kreuztabelle A (Zeilen) gegen B (Spalten)."""
    a = b_history[("A", "regime")]
    b = b_history[("B", "regime")]
    both = pd.DataFrame({"A": a, "B": b}).dropna()
    rate = float((both["A"] == both["B"]).mean()) if len(both) else float("nan")
    table = pd.crosstab(both["A"], both["B"]).reindex(
        index=list(QUADRANTS), columns=[*QUADRANTS, "financial_stress"], fill_value=0
    )
    return rate, table.loc[:, (table != 0).any()]


def scenario(
    ctx: Context,
    method_overlay_strength: float,
    base_method: str,
    tracking_error: float,
    base_currency: str,
    simulations: int = 0,
) -> View:
    """Rechnet eine Empfehlung mit geänderten Einstellungen; die Konfiguration bleibt unberührt.

    Das Ergebnis trägt das Kennzeichen „Szenario“ (9.4).
    """
    from navigator.allocation.recommend import (
        RecommendInputs,
        in_currency,
        inputs_folder,
        load_and_recommend,
        recommend_from,
    )

    config = ctx.config.model_copy(deep=True)
    config.debt_cycle.overlay_strength = method_overlay_strength
    target = config.base.outputs["target_weights"]
    target["tracking_error_max"] = tracking_error
    config.currency.base = base_currency
    current = ctx.view("recommend")
    inputs = RecommendInputs.load(inputs_folder(ctx.paths))
    if inputs is not None and current is not None:
        asof = pd.Timestamp(str(current.values["asof"]))
        if inputs.currency != base_currency:
            inputs = in_currency(inputs, config, ctx.paths, asof)
        rec = recommend_from(inputs, config, asof, True, None, simulations, base_method)
    else:
        rec = load_and_recommend(config, ctx.paths, None, True, None, simulations, base_method)
    label = (
        f"Stärke des Schuldenzyklus {pct(method_overlay_strength, 0)}, "
        f"Basis {BASES[base_method]}, Tracking Error höchstens {pct(tracking_error)}, "
        f"Währung {base_currency}"
    )
    return recommendation_view(rec, config, scenario=label)
