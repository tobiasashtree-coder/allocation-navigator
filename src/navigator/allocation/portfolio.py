"""Ist-Portfolio einlesen und Umschichtungsliste zum Ziel berechnen (Spezifikation 7.3 iii)."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from navigator.allocation.base import WORLD, WORLD_NAME, bundle_world, unbundle_world
from navigator.allocation.chain import CAP_TOLERANCE, caps_array, rebalance_core
from navigator.allocation.holding import HoldingRisk, keep_substitutes, world_orders
from navigator.allocation.quotas import (
    CURRENCY,
    TOLERANCE,
    foreign_share,
    group_bounds,
    group_totals,
    quota_step,
    straight_step,
    within_quotas,
)
from navigator.config import AppConfig
from navigator.formatting import de, pct
from navigator.paths import write_atomic

FILE_NAME = "portfolio.csv"
CLASS_COLUMNS = ("asset", "klasse", "kürzel", "kuerzel", "assetklasse", "name")
AMOUNT_COLUMNS = ("betrag", "wert", "amount", "marktwert")
RESERVE = "reserve"
RESERVE_NAME = "Notreserve (bleibt unangetastet)"
"""Zeile im Portfolio, die nirgends in Gewichte oder Aufträge eingeht (E-201)."""
UNLIMITED = 1e6
"""Keine Umschlaggrenze."""
WEIGHT_COLUMNS = ("weight", "gewicht", "gewicht %", "anteil", "anteil %")


class PortfolioError(ValueError):
    """Verständliche Meldung zu einer nicht lesbaren Portfolio-Datei."""


@dataclass(frozen=True)
class Stamp:
    """Von wann die eingetragenen Beträge sind und in welcher Währung (E-169)."""

    day: pd.Timestamp
    currency: str = ""  # leer, wenn die Datei nicht aus der Anwendung stammt


@dataclass
class Portfolio:
    """Aktuelle Gewichte (Summe 1, inklusive ``cash``) und, falls bekannt, der Gesamtwert."""

    weights: pd.Series
    total: float | None = None
    notes: list[str] = field(default_factory=list)
    trades: list[dict[str, Any]] = field(default_factory=list)  # bestätigte Umschichtungen
    stamp: Stamp | None = None  # Stand und Währung der Beträge
    trades_broken: str = ""  # Name der Datei, wenn die Umschichtungen nicht lesbar sind
    world: float = 0.0  # Anteil eines Weltfonds; in ``weights`` auf die Regionen verteilt
    reserve: float = 0.0  # Notreserve wie eingetragen (Betrag oder Prozent); zählt nirgends mit

    @property
    def scale(self) -> float:
        """Summe der angelegten Werte in der Einheit der Datei (Beträge oder Prozent)."""
        return self.total or 100.0 - self.reserve


def stamp_file(path: Path) -> Path:
    """Datei mit Stand und Währung neben der Portfolio-Datei."""
    return path.with_suffix(".stand.json")


def write_stamp(path: Path, day: pd.Timestamp, currency: str) -> None:
    """Merkt sich Stand und Währung zu genau diesem Inhalt der Portfolio-Datei."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    state = {"inhalt": digest, "stand": f"{day:%Y-%m-%d}", "waehrung": currency}
    write_atomic(stamp_file(path), json.dumps(state))


def read_stamp(path: Path) -> Stamp:
    """Stand der Beträge; wurde die Datei von Hand geändert, gilt ihr Änderungsdatum."""
    changed = pd.Timestamp(datetime.fromtimestamp(path.stat().st_mtime).date())
    try:
        state = json.loads(stamp_file(path).read_text(encoding="utf-8"))
        if state["inhalt"] == hashlib.sha256(path.read_bytes()).hexdigest():
            return Stamp(pd.Timestamp(state["stand"]), str(state["waehrung"]))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return Stamp(changed)


def roll_forward(values: pd.Series, returns: pd.DataFrame, since: pd.Timestamp) -> pd.Series:
    """Beträge mit den Monatsrenditen nach dem Monat ``since`` fortgeschrieben (Näherung).

    Der angebrochene Monat des alten Stands zählt nicht mit; Klassen ohne Rendite bleiben gleich.
    """
    later = returns[returns.index > since + pd.offsets.MonthEnd(0)]
    growth = (1.0 + later.reindex(columns=values.index).fillna(0.0)).prod()
    return values * growth


def parse_number(text: str) -> float:
    """Zahl in deutscher oder englischer Schreibweise („1.234,56“, „1,234.56“, „12,5 %“)."""
    raw = re.sub(r"[%€\s\u00a0\u202f']|(?i:EUR(O)?|USD|CHF|GBP)", "", text)
    if not raw:
        return 0.0
    if "," in raw and "." in raw:
        whole = re.split(r"[.,](?=[^.,]*$)", raw)[0]  # vor dem Dezimalzeichen: Dreiergruppen
        if not re.fullmatch(r"-?\d{1,3}([.,]\d{3})+", whole) or len(set(whole) & {".", ","}) > 1:
            raise ValueError(f"keine Zahl: {text}")
        decimal = "," if raw.rfind(",") > raw.rfind(".") else "."
        raw = raw.replace("." if decimal == "," else ",", "").replace(",", ".")
    elif "," in raw:
        many = re.fullmatch(r"[1-9]\d{0,2}(,\d{3}){2,}", raw)  # „1,250,000“
        raw = raw.replace(",", "" if many else ".")
    elif re.fullmatch(r"[1-9]\d{0,2}(\.\d{3})+", raw):  # „50.000“ ist deutsch für 50000
        raw = raw.replace(".", "")
    value = float(raw)
    if not math.isfinite(value):  # float("nan") und float("inf") gelten in Python als Zahl
        raise ValueError(f"keine Zahl: {text}")
    return value


def asset_key(text: str, config: AppConfig) -> str | None:
    """Kürzel zu einem Kürzel oder Klassennamen (Groß-/Kleinschreibung egal)."""
    wanted = text.strip().casefold()
    if wanted in (WORLD, WORLD_NAME.casefold(), "aktien weltweit", "weltfonds"):
        return WORLD
    if wanted in (RESERVE, RESERVE_NAME.casefold(), "notreserve", "notgroschen"):
        return RESERVE
    for key, spec in config.universe.assets.items():
        if wanted in (key.casefold(), spec.name.casefold()):
            return key
    return None


def _read_text(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise PortfolioError(f"{path.name}: Zeichensatz nicht lesbar, bitte als CSV (UTF-8) speichern.")


def read_portfolio(path: Path, config: AppConfig) -> Portfolio:
    """Liest eine Portfolio-CSV (Trennzeichen ``;``, ``,`` oder Tab; Excel-Export geht).

    Spalte 1: Klasse (Name oder Kürzel). Spalte 2: Betrag oder Gewicht. Unbekannte Klassen
    führen zu einer Fehlermeldung, damit nie unbemerkt ein Teil des Vermögens fehlt.
    """
    if not path.exists():
        raise PortfolioError(f"Portfolio-Datei nicht gefunden: {path}")
    lines = [line for line in _read_text(path).splitlines() if line.strip()]
    if len(lines) < 2:
        raise PortfolioError(f"{path.name}: Kopfzeile und mindestens eine Zeile erwartet.")
    header = lines[0]
    delimiter = max((";", "\t", ","), key=header.count)
    rows = list(csv.reader(lines, delimiter=delimiter))
    columns = [c.strip().casefold() for c in rows[0]]
    col_class = next((i for i, c in enumerate(columns) if c in CLASS_COLUMNS), None)
    col_amount = next(
        (i for i, c in enumerate(columns) if c.split(" in ")[0] in AMOUNT_COLUMNS), None
    )
    col_weight = next((i for i, c in enumerate(columns) if c in WEIGHT_COLUMNS), None)
    col_value = col_amount if col_amount is not None else col_weight
    if col_class is None or col_value is None:
        raise PortfolioError(
            f"{path.name}: Es fehlen Spalten. Erwartet werden „Klasse“ und „Betrag“ "
            f"(oder „Gewicht“), gefunden: {', '.join(rows[0])}."
        )
    values: dict[str, float] = {}
    unknown: list[str] = []
    for number, row in enumerate(rows[1:], start=2):
        if len(row) <= max(col_class, col_value) or not row[col_class].strip():
            continue
        if len(row) > len(rows[0]):
            raise PortfolioError(
                f"{path.name}, Zeile {number}: mehr Spalten als in der Kopfzeile. Bei Beträgen "
                "mit Dezimalkomma bitte Semikolon als Trennzeichen verwenden."
            )
        key = asset_key(row[col_class], config)
        if key is None:
            unknown.append(row[col_class].strip())
            continue
        try:
            value = parse_number(row[col_value])
        except ValueError:
            raise PortfolioError(
                f"{path.name}, Zeile {number}: „{row[col_value]}“ ist keine Zahl."
            ) from None
        if value < 0:
            raise PortfolioError(f"{path.name}, Zeile {number}: negativer Wert ist nicht erlaubt.")
        values[key] = values.get(key, 0.0) + value
    if unknown:
        names = ", ".join(a.name for a in config.universe.assets.values())
        raise PortfolioError(
            f"{path.name}: unbekannte Klasse(n): {', '.join(unknown)}. Erlaubt sind: {names}."
        )
    total = sum(values.values())
    reserve = values.pop(RESERVE, 0.0)
    split = unbundle_world(pd.Series(values, dtype="float64"), config)
    out = portfolio_from_values({str(k): float(v) for k, v in split.items()}, is_amount=False)
    if col_amount is not None and not abs(total - 100) < 0.5:  # sonst Prozentwerte
        out.total = total - reserve
    out.world = float(values.get(WORLD, 0.0)) / sum(values.values())
    out.reserve = reserve
    if col_amount is None and min(abs(total - 100.0), abs(total - 1.0) * 100.0) > 0.5:
        out.notes.append(
            f"Die Gewichte in {path.name} ergeben {de(total, 1)} statt 100. Gerechnet ist, als "
            "wären sie das ganze Vermögen; fehlt eine Position, bitte ergänzen."
        )
    out.stamp = read_stamp(path)
    history = path.with_name(path.name.replace("portfolio", "umschichtungen"))
    try:
        out.trades = read_trades(history.with_suffix(".json"))
    except PortfolioError:
        out.trades_broken = history.with_suffix(".json").name
    return out


def portfolio_from_values(values: dict[str, float], is_amount: bool = True) -> Portfolio:
    """Portfolio aus Beträgen (oder Gewichten) je Klasse."""
    series = pd.Series(values, dtype="float64")
    total = float(series.sum()) if len(series) else 0.0
    if total <= 0:
        raise PortfolioError("Das Portfolio ist leer (Summe 0).")
    percent = abs(total - 100) < 0.5  # Prozentwerte statt Beträgen eingetragen
    return Portfolio(series / total, total if is_amount and not percent else None)


def write_portfolio(path: Path, values: dict[str, float], config: AppConfig) -> Path:
    """Schreibt ein Portfolio so, dass deutsches Excel es direkt öffnet."""
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(["Klasse", "Betrag"])
        names = {k: a.name for k, a in config.universe.enabled_assets().items()}
        if values.get(WORLD, 0.0) > 0:
            names = {WORLD: WORLD_NAME} | names
        for key, name in names.items():
            writer.writerow([name, f"{values.get(key, 0.0):.2f}".replace(".", ",")])
        if values.get(RESERVE, 0.0) > 0:
            writer.writerow([RESERVE_NAME, f"{values[RESERVE]:.2f}".replace(".", ",")])
    return path


def holdings(portfolio: Portfolio, config: AppConfig) -> pd.Series:
    """Gewichte, wie sie im Depot liegen: der Weltfonds als eine Position, Regionen nur direkt."""
    if portfolio.world <= 0:
        return portfolio.weights
    mix = pd.Series(config.base.equity_mix, dtype="float64")
    direct = portfolio.weights.sub(portfolio.world * mix / mix.sum(), fill_value=0.0)
    out = direct.clip(lower=0.0)
    out[WORLD] = portfolio.world
    return out


@dataclass
class TradePlan:
    """Umschichtungen vom Ist-Portfolio zum Ziel."""

    table: pd.DataFrame  # Klasse, Ist, Ziel, Änderung, Neu, Aktion, Betrag
    needed: bool
    turnover: float
    message: str
    notes: list[str] = field(default_factory=list)
    urgent: bool = False  # jetzt handeln; sonst hat es bis zum Quartalsende Zeit
    violations: list[str] = field(default_factory=list)  # verletzte Vorgaben des Anlegers
    risk: HoldingRisk | None = None  # Risiko des Bestands gegen das Ziel (E-178)
    capped: bool = False  # die Umschlaggrenze kürzt diese Umschichtung
    at_once: bool = False  # „Auf einmal“ gewählt
    risky: bool = False  # Bestand deutlich riskanter als das Ziel oder die eigene Grenze
    arrival: pd.Timestamp | None = None  # Quartalsende, zu dem das Ziel in Schritten erreicht ist


def read_trades(path: Path) -> list[dict[str, Any]]:
    """Bestätigte Umschichtungen; leer ohne Datei, ``PortfolioError`` bei einer beschädigten."""
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [{"quartal": str(x["quartal"]), "verkauft": float(x["verkauft"])} for x in data]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PortfolioError(f"{path.name} ist beschädigt") from exc


def used_turnover(trades: list[dict[str, Any]], asof: pd.Timestamp) -> float:
    """Im laufenden Quartal schon verkaufter Anteil (E-141)."""
    due = str(_quarter_end(asof).date())
    return float(sum(x["verkauft"] for x in trades if x["quartal"] == due))


def record_trades(path: Path, asof: pd.Timestamp, sold: float) -> None:
    """Merkt sich eine ausgeführte Umschichtung für die Quartalsgrenze."""
    try:
        known = read_trades(path)
    except PortfolioError:  # beschädigte Datei als Sicherung behalten und neu beginnen
        path.replace(path.with_suffix(".defekt.json"))
        known = []
    entries = [*known, {"quartal": str(_quarter_end(asof).date()), "verkauft": sold}]
    write_atomic(path, json.dumps(entries, indent=1))


def _quarter_end(asof: pd.Timestamp) -> pd.Timestamp:
    return asof + pd.offsets.QuarterEnd(0)


def quarter_key(asof: pd.Timestamp) -> str:
    """Quartal von ``asof`` als Datum seines letzten Tags."""
    return str(_quarter_end(asof).date())


def arrival_date(
    plan: TradePlan, target: pd.Series, config: AppConfig, asof: pd.Timestamp
) -> pd.Timestamp | None:
    """Quartalsende, zu dem das Ziel ohne Kursbewegungen erreicht ist (E-178)."""
    when = _quarter_end(asof)
    for _ in range(40):
        held = plan.table["Neu"].astype(float).clip(lower=0.0)
        world = float(held.get(WORLD, 0.0))
        following = when + pd.offsets.QuarterEnd(1)
        after = Portfolio(unbundle_world(held, config), world=world)
        plan = trade_plan(after, target, config, following, forecast=False)
        if not plan.needed:
            return pd.Timestamp(when)
        when = following
    return None


def example_isins(config: AppConfig) -> dict[str, str]:
    """ISIN des Beispielfonds je Klasse, auch für den Weltfonds."""
    out = {k: a.example.isin for k, a in config.universe.assets.items() if a.example is not None}
    if config.base.world_fund is not None:
        out[WORLD] = config.base.world_fund.isin
    return out


def quota_breaches(weights: pd.Series, config: AppConfig) -> list[str]:
    """Meldungen zu verletzten Gruppenquoten des gehaltenen Portfolios."""
    totals = group_totals(weights, config)
    texts = []
    for name, (low, high) in group_bounds(config).items():
        now = float(totals.get(name, 0.0))
        if now > high + TOLERANCE:
            texts.append(
                f"**Quote überschritten:** {name} {pct(now)}, erlaubt sind höchstens {pct(high)}."
            )
        elif now < low - TOLERANCE:
            texts.append(
                f"**Quote unterschritten:** {name} {pct(now)}, verlangt sind mindestens {pct(low)}."
            )
    return texts


def _breaks_quota(weights: np.ndarray, groups: list[str], config: AppConfig) -> bool:
    totals = pd.Series(weights).groupby(np.array(groups, dtype=object)).sum()
    return any(
        not low - TOLERANCE - 1e-9 <= float(totals.get(g, 0.0)) <= high + TOLERANCE + 1e-9
        for g, (low, high) in group_bounds(config).items()
    )


def drop_small_trades(
    delta: np.ndarray, current: np.ndarray, caps: np.ndarray, minimum: float, band: float = 0.0
) -> np.ndarray:
    """Lässt Aufträge unter ``minimum`` weg und gleicht Käufe und Verkäufe wieder aus (E-117).

    Die größere Seite wird anteilig gekürzt; dadurch entfernt sich keine Klasse von ihrem Ziel.
    Verkäufe über einer Obergrenze bleiben immer. Bliebe eine Seite leer, gilt der volle Plan nur,
    wenn er mindestens ``band`` bewegt oder Pflichtverkäufe enthält; sonst entfällt er (E-148).
    """
    room = np.where(caps > 0, CAP_TOLERANCE, 1e-9)
    forced = (current > caps + room) & (delta < 0)
    out = np.asarray(delta, dtype=float)
    while True:  # das Kürzen einer Seite kann weitere Aufträge unter die Mindestgröße drücken
        keep = (np.abs(out) >= minimum - 1e-12) | forced
        out = np.where(keep, out, 0.0)
        buys, sells = float(out[out > 0].sum()), float(-out[out < 0].sum())
        if buys <= 1e-12 or sells <= 1e-12:
            worth = forced.any() or float(np.abs(delta).sum()) / 2.0 >= band
            return delta if worth else np.zeros_like(delta)
        volume = min(buys, sells)
        out = np.asarray(np.where(out > 0, out * volume / buys, out * volume / sells))
        small = (np.abs(out) > 1e-12) & (np.abs(out) < minimum - 1e-12) & ~forced
        if not small.any():
            whole = np.allclose(out[forced], delta[forced])  # Pflichtverkäufe nie kürzen
            return out if whole else delta


def trade_plan(
    portfolio: Portfolio,
    target: pd.Series,
    config: AppConfig,
    asof: pd.Timestamp,
    risk: HoldingRisk | None = None,
    forecast: bool = True,
) -> TradePlan:
    """Umschichtungsliste mit No-Trade-Band und Umschlaggrenze (E-91).

    Bestätigte Umschichtungen desselben Quartals zählen auf die Grenze (E-141). Ausgeschlossene
    Klassen und Überschreitungen von Obergrenzen werden zuerst und vollständig verkauft (E-140).
    Hat der Anleger für dieses Quartal „Auf einmal“ gewählt, entfällt die Umschlaggrenze (E-178).
    ``risk`` vergleicht Bestand und Ziel; ``forecast`` rechnet aus, wann das Ziel erreicht ist.
    """
    used = used_turnover(portfolio.trades, asof)
    quota_texts = quota_breaches(portfolio.weights.fillna(0.0), config)
    weights = portfolio.weights.fillna(0.0)
    # Enthält der Weltfonds eine ausgeschlossene Region, wird er ganz verkauft. Der Erlös zählt wie
    # freies Geld: Er füllt Untergewichte bis zum Ziel, nie darüber hinaus (E-190).
    barred = [a for a in config.base.equity_mix if a in config.base.exclude]
    fund_sold = portfolio.world if barred and portfolio.world > 5e-5 else 0.0
    if fund_sold:
        weights = holdings(portfolio, config).fillna(0.0).drop(WORLD)
        weights["cash"] = float(weights.get("cash", 0.0)) + fund_sold
    held = bundle_world(weights, config)
    target, kept = keep_substitutes(held, bundle_world(target.fillna(0.0), config), config)
    out = config.base.outputs["target_weights"]
    band = float(out.get("no_trade_band_pp", 2.0)) / 100.0
    limit = quarter_limit = float(out.get("turnover_max_quarter", 0.20))
    at_once = config.base.outputs.get("at_once") == quarter_key(asof)
    if at_once:
        limit = UNLIMITED
    if portfolio.trades_broken:
        used = limit  # vorsichtig: nur Pflichtverkäufe, bis die Datei geklärt ist
    assets = list(target.index) + [a for a in held.index if a not in target.index]
    cur = held.reindex(assets).fillna(0.0).to_numpy()
    tgt = target.reindex(assets).fillna(0.0).to_numpy()
    is_cash = np.array([a == "cash" for a in assets])
    banned = np.array([a in config.base.exclude for a in assets])
    caps = np.where(banned, 0.0, caps_array(config, assets))
    forced = cur > caps + np.where(banned, 1e-6, CAP_TOLERANCE)
    over_cap = forced.copy()
    groups = {k: a.group for k, a in config.universe.assets.items()} | {WORLD: "Aktien"}
    member_of = [str(groups[a]) for a in assets]
    # Verletzte Quoten zuerst und vollständig, danach der übliche Schritt innerhalb der Quoten
    first = quota_step(cur, tgt, member_of, is_cash, config, over_cap)
    moved = float(np.where(is_cash, 0.0, np.maximum(cur - first, 0.0)).sum())
    new = rebalance_core(first, tgt, caps, band, limit, is_cash, used + fund_sold + moved)
    if not within_quotas(new, first, member_of, config):
        new = straight_step(first, tgt, is_cash, limit - used - fund_sold - moved)
    minimum = float(out.get("min_trade_pp", 0.0)) / 100.0
    small = drop_small_trades(new - cur, cur, caps, minimum, band)
    if _breaks_quota(cur + small, member_of, config):
        small = new - cur  # auch kleine Aufträge zählen, wenn sonst eine Quote verletzt bliebe
    dropped = int(((np.abs(new - cur) > 5e-5) & (np.abs(small) <= 5e-5)).sum())
    unbounded, new = new, cur + small
    delta = small
    # Umschlaggrenze aktiv? Vergleich mit dem unbeschränkten Schritt.
    full = rebalance_core(cur, tgt, caps, band, 0.0, is_cash)
    names = {k: a.name for k, a in config.universe.assets.items()} | {WORLD: WORLD_NAME}
    up = np.where(is_cash, "aufstocken", "kaufen")
    down = np.where(is_cash, "abbauen", "verkaufen")
    # Nur wenn danach noch etwas zu handeln bleibt, bremst die Grenze wirklich
    remaining = float(np.abs(tgt - new).max())
    capped = not np.allclose(full, unbounded, atol=1e-9) and remaining >= band - 1e-9
    region_names, region_cur = list(assets), cur
    largest = float(np.abs(tgt - cur).max())
    split_world = portfolio.world > 5e-5 and WORLD not in assets and not fund_sold
    if split_world:  # Regionen lassen sich nicht einzeln aus dem Weltfonds verkaufen (E-179)
        sold = float(np.where(is_cash, 0.0, np.maximum(-delta, 0.0)).sum())
        free = UNLIMITED if forced.any() or quota_texts else max(0.0, limit - used - sold)
        mix = pd.Series(config.base.equity_mix, dtype="float64")
        orders = world_orders(
            cur,
            tgt,
            delta,
            (mix / mix.sum()).reindex(assets).fillna(0.0).to_numpy(),
            portfolio.world,
            minimum,
            free,
        )
        assets = [WORLD, *assets]
        cur = np.append(orders.fund[0], orders.current)
        tgt = np.append(orders.fund[1], orders.target)
        delta = np.append(orders.fund[2], orders.delta)
        is_cash = np.append(False, is_cash)
        up, down = np.append("kaufen", up), np.append("verkaufen", down)
        forced = np.append(bool(forced.any() and orders.fund[2] < -5e-5), forced)
        capped = capped or orders.cut
    if fund_sold:
        cur, delta = cur - fund_sold * is_cash, delta + fund_sold * is_cash
        assets = [WORLD, *assets]
        cur, tgt = np.append(fund_sold, cur), np.append(0.0, tgt)
        delta = np.append(-fund_sold, delta)
        is_cash = np.append(False, is_cash)
        up, down = np.append("kaufen", up), np.append("verkaufen", down)
        forced = np.append(True, forced)
    table = pd.DataFrame(
        {
            "Klasse": [names.get(a, a) for a in assets],
            "Ist": cur,
            "Ziel": tgt,
            "Änderung": delta,
            "Neu": cur + delta,
            "Aktion": np.where(delta > 5e-5, up, np.where(delta < -5e-5, down, "–")),
        },
        index=pd.Index(assets, name="asset"),
    )
    isins = example_isins(config)
    table["ISIN"] = [isins.get(a, "–") for a in assets]
    if split_world or fund_sold:
        table.loc[WORLD, "ISIN"] = "dein Weltfonds"
    if portfolio.total is not None:
        table["Betrag"] = delta * portfolio.total
    needed = bool((np.abs(delta) > 5e-5).any())
    sells = float(np.where((delta < 0) & ~is_cash, -delta, 0.0).sum())
    notes = list(portfolio.notes)
    violations = list(quota_texts)
    if fund_sold:
        inside = " und ".join(names[a] for a in barred)
        violations.append(
            f"**Verstoß gegen deine Vorgaben:** Dein Weltfonds ({pct(fund_sold)}) enthält "
            f"{inside}, das hast du ausgeschlossen. Deshalb wird er ganz verkauft; der Erlös füllt "
            "zuerst auf, was unter dem Ziel liegt."
        )
    for i in np.flatnonzero(over_cap):
        name, share = names.get(region_names[i], region_names[i]), pct(region_cur[i])
        violations.append(
            f"**Verstoß gegen deine Vorgaben:** {name} ({share}) hast du ausgeschlossen."
            if banned[i]
            else f"**Obergrenze überschritten:** {name} ({share}) liegt über der Grenze des "
            f"Programms von {pct(caps[i], 0)}."
        )
    if kept:
        short = [names[a].split(" (")[0] for a in kept]
        names_kept = " und ".join([", ".join(short[:-1])] * (len(short) > 1) + short[-1:])
        counts = "zählt" if len(short) == 1 else "zählen"
        notes.append(
            f"Behalten möglich: {names_kept} {counts} hier zum Ziel der verwandten Anlage, die "
            "„Kompakt“ sonst vorsieht. So sparst du dir einen Tausch. Schwankung und Rückgang "
            "deines Ziels sind mit diesen Fonds gerechnet."
        )
    if quota_texts and needed:
        notes.append(
            "Nach diesen Aufträgen sind alle Quoten eingehalten."
            if not _breaks_quota(new, member_of, config)
            else "Einzelne Quoten sind erst nach weiteren Schritten eingehalten."
        )
    if portfolio.trades_broken:
        notes.append(
            f"Die Datei {portfolio.trades_broken} ist beschädigt. Deshalb ist unbekannt, wie viel "
            "du in diesem Quartal schon verkauft hast; gezeigt werden nur Pflichtverkäufe und die "
            "Anlage von freiem Geld. Hast du noch nichts verkauft, lösche die Datei."
        )
    held_foreign = foreign_share(portfolio.weights.fillna(0.0), config)
    if (allowed := config.base.quotas.get(CURRENCY, (0.0, 1.0))[1]) < held_foreign - TOLERANCE:
        notes.append(
            f"Fremdwährung: Dein Portfolio enthält {pct(held_foreign)}, erlaubt sind "
            f"{pct(allowed)}. Das gilt, soweit du keine abgesicherten Anteilsklassen hältst; sonst "
            f"sichere {pct(held_foreign - allowed)} des Vermögens ab."
        )
    if split_world:
        notes.append(
            "Bei den Aktienregionen zählt hier nur, was du neben dem Weltfonds einzeln hältst. "
            "Zusammen mit ihrem Anteil am Weltfonds ergibt das Ziel die empfohlene Gewichtung."
        )
    if split_world and abs(orders.fund[2]) > 5e-5:
        notes.append(
            "Aus deinem Weltfonds lässt sich keine einzelne Region verkaufen. Deshalb verkaufst du "
            + (
                "den ganzen Fonds"
                if orders.fund[0] + orders.fund[2] < 5e-5
                else "einen Teil des Fonds"
            )
            + " und kaufst fehlende Regionen einzeln nach. Mit weniger Aufträgen "
            "geht es, wenn du unter „Mein Profil“ die Umsetzung „Kompakt“ wählst."
        )
    if split_world and not needed and abs(orders.fund[0] - orders.fund[1]) >= band:
        notes.append(
            "Dein Weltfonds enthält schon alle Regionen. Zusammen mit deinen übrigen Aktienfonds "
            "liegt jede Region nahe am Ziel; deshalb bleibt er, auch wenn in der Tabelle neben ihm "
            "ein kleineres Ziel steht."
        )
    if used > 5e-4 and not portfolio.trades_broken and not at_once:
        notes.append(
            f"In diesem Quartal hast du schon {pct(used)} verkauft; für weitere Verkäufe bleiben "
            f"{pct(max(0.0, limit - used))}."
        )
    if needed and capped:
        notes.append(
            f"Die Umschlaggrenze ({pct(quarter_limit, 0)} je Quartal) greift: erster Schritt "
            "Richtung Ziel, der Rest folgt in den nächsten Quartalen."
        )
    if needed and dropped:
        few = dropped == 1
        notes.append(
            f"{dropped} kleine {'Anpassung' if few else 'Anpassungen'} unter "
            f"{de(float(out['min_trade_pp']))} Prozentpunkten {'ist' if few else 'sind'} "
            "weggelassen; die übrigen Aufträge gleichen sich aus."
        )
    # Reihenfolge der Ausführung: erst verkaufen, dann kaufen, jeweils das Größte zuerst
    order = np.lexsort((-np.abs(delta), ~forced, delta > 5e-5, np.abs(delta) <= 5e-5))
    table = table.iloc[order]
    # Nahe am Ziel gibt es nichts zu tun; passt das Ziel selbst nicht zur Grenze, warnt das Profil
    risky = risk is not None and risk.too_high and (needed or largest >= band)
    danger = "" if risk is None else risk.headline
    due = _quarter_end(asof)
    invested = float(np.where(is_cash & (delta < 0), -delta, 0.0).sum())
    urgent = needed and (bool(forced.any()) or bool(quota_texts) or invested >= band or asof == due)
    urgent = urgent or risky or (needed and at_once)
    spent_all = limit > 0 and used + fund_sold + moved >= limit - 5e-4
    if not needed and capped and spent_all:
        message = (
            f"Für dieses Quartal erledigt: Mehr als {pct(quarter_limit, 0)} werden je Quartal "
            f"nicht verkauft. Der nächste Schritt ist zum "
            f"{due + pd.offsets.QuarterEnd(1):%d.%m.%Y} dran."
            + (" Bis dahin bleibt dein Bestand riskanter als dein Ziel." if risky else "")
        )
    elif not needed and largest >= band:
        message = (
            f"Zurzeit keine sinnvollen Aufträge: Alle Schritte wären kleiner als "
            f"{de(float(out['min_trade_pp']))} Prozentpunkte (größte Abweichung vom Ziel "
            f"{de(largest * 100)} Pp.)."
        )
    elif not needed:
        message = (
            f"Kein Handlungsbedarf: Keine Klasse weicht um {de(band * 100, 0)} Prozentpunkte "
            f"oder mehr vom Ziel ab (größte Abweichung {de(largest * 100)} Pp.)."
        )
    else:
        count = int(((np.abs(delta) > 5e-5) & ~is_cash).sum())
        idle = float(delta[is_cash].sum())
        extra = (
            "" if abs(idle) <= 5e-5 else ", dazu Cash " + ("aufbauen" if idle > 0 else "abbauen")
        )
        when = (
            "Das sind nur Pflichtverkäufe und die Anlage von freiem Geld, weil unklar ist, wie "
            "viel du in diesem Quartal schon verkauft hast."
            if portfolio.trades_broken
            else "Der Stichtag ist ein Quartalsende, also ein regulärer Umschichtungstermin."
            if asof == due and not at_once
            else "Diese Aufträge bringen dich auf einmal ans Ziel."
            if at_once and remaining < band
            else "Danach bleibt bei einzelnen Klassen ein Abstand von bis zu "
            f"{de(remaining * 100)} Prozentpunkten; der Rest folgt mit der nächsten Umschichtung."
            if at_once
            else f"Dein Portfolio verletzt eine Vorgabe. {danger}; erledige deshalb alle Aufträge "
            "bald, nicht erst zum Quartalsende."
            if risky and (forced.any() or quota_texts)
            else "Dein Portfolio verletzt eine Vorgabe; das zu beheben kommt zuerst. Alles Übrige "
            f"hat bis zum Quartalsende Zeit ({due:%d.%m.%Y})."
            if urgent and (forced.any() or quota_texts)
            else f"{danger}; warte mit den Aufträgen nicht bis zum Quartalsende."
            if risky
            else "Freies Geld kannst du sofort anlegen. Wer in Schritten einsteigt, verteilt es "
            "auf mehrere Monate"
            + (
                f"; Verkäufe haben bis zum Quartalsende Zeit ({due:%d.%m.%Y})."
                if sells > 5e-4
                else "."
            )
            if urgent
            else "Vorher musst du nichts tun."
        )
        what = f"Umschlag {pct(sells)}"
        if invested > 5e-4:
            what += f", Neuanlage aus dem Geldmarkt {pct(invested)}"
        head = "Handlungsbedarf" if urgent else f"Vorgemerkt für das Quartalsende ({due:%d.%m.%Y})"
        unit = "Klasse" if count == 1 else "Klassen"
        message = f"{head}: {count} {unit} anpassen{extra}, {what}. {when}"
    plan = TradePlan(table, needed, sells, message, notes, urgent, violations, risk)
    plan.capped, plan.at_once, plan.risky = capped and not at_once, at_once, risky
    if forecast and needed and plan.capped and not portfolio.trades_broken:
        plan.arrival = arrival_date(plan, target, config, asof)
        if plan.arrival is not None:
            notes.append(
                "In Schritten ist das Ziel ohne Kursbewegungen zum "
                f"{plan.arrival:%d.%m.%Y} erreicht."
            )
    return plan


def partly_executed(plan: TradePlan, done: list[str]) -> tuple[pd.Series, float]:
    """Gewichte nach den ausgeführten Aufträgen ``done`` und der dabei verkaufte Anteil (E-162).

    Was die ausgeführten Aufträge übrig lassen, liegt danach als Geldmarkt im Portfolio.
    """
    table = plan.table
    ticked = np.array([str(a) in done for a in table.index])
    new = pd.Series(np.where(ticked, table["Neu"], table["Ist"]), index=table.index, dtype=float)
    risky = table.index != "cash"
    rest = 1.0 - float(new[risky].sum())
    if rest < -5e-4:
        raise PortfolioError(
            f"Die angekreuzten Käufe sind um {pct(-rest)} größer als das freie Geld. Bitte auch "
            "die "
            "Verkäufe ankreuzen, die sie bezahlt haben."
        )
    out = new[risky]
    if rest > 5e-9 or "cash" in table.index:
        out["cash"] = max(0.0, rest)
    sold = np.where(ticked & risky, np.maximum(-table["Änderung"].to_numpy(dtype=float), 0.0), 0.0)
    return out / out.sum(), float(sold.sum())
