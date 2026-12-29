"""Befunde der achten Prüfung (E-159 bis E-164)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from navigator.allocation.base import market_mix, profile_base
from navigator.allocation.chain import build_target, quiet_reason
from navigator.allocation.portfolio import (
    Portfolio,
    PortfolioError,
    partly_executed,
    trade_plan,
)
from navigator.allocation.quotas import (
    CURRENCY,
    apply_quotas,
    foreign_share,
    group_totals,
    quota_problem,
    quota_table,
)
from navigator.config import QUADRANTS, AppConfig
from navigator.data.own import OwnFileError, read_own, save_upload
from navigator.data.validate import currency_switches, suspicious_returns
from navigator.paths import ProjectPaths
from navigator.settings import (
    apply_settings,
    confirm_price,
    read_confirmed_prices,
    save_profile,
    with_choice,
)

ASOF = pd.Timestamp("2026-11-30")


@pytest.fixture(name="config")
def own_config(config: AppConfig) -> AppConfig:
    """Eigene Kopie: Diese Tests ändern die Konfiguration."""
    return config.model_copy(deep=True)


@pytest.fixture
def returns(config: AppConfig) -> pd.DataFrame:
    rng = np.random.default_rng(8)
    names = list(config.universe.enabled_assets())
    size = np.array([0.0003 if n == "cash" else 0.01 + 0.002 * i for i, n in enumerate(names)])
    days = pd.date_range(end=ASOF, periods=420, freq="ME")
    return pd.DataFrame(rng.normal(0.003, 1, (420, len(names))) * size, days, names)


# --------------------------------------------------------------- damalige Marktgewichte (E-159)
def test_market_mix_uses_only_what_was_known(config: AppConfig, returns: pd.DataFrame) -> None:
    when = pd.Timestamp("2012-06-30")
    known = returns[returns.index <= when]
    before = market_mix(known, config)
    changed = returns.copy()
    changed.loc[changed.index > when] += 0.5
    config.base.equity_mix_history[2016] = dict.fromkeys(config.base.equity_mix, 0.25)
    assert market_mix(changed[changed.index <= when], config) == before
    assert sum(before.values()) == pytest.approx(1.0)


def test_market_mix_starts_at_the_anchor_and_drifts(
    config: AppConfig, returns: pd.DataFrame
) -> None:
    flat = returns * 0.0
    at_anchor = market_mix(flat[flat.index <= "2009-12-31"], config)
    assert at_anchor["equity_us"] == pytest.approx(0.45)
    flat.loc["2010-01-31", "equity_us"] = 1.0  # verdoppelt
    later = market_mix(flat[flat.index <= "2010-12-31"], config)
    assert later["equity_us"] == pytest.approx(0.9 / 1.45)
    assert market_mix(flat[flat.index <= "2009-12-30"], config) != at_anchor  # noch nicht bekannt


# --------------------------------------------------------------------------- Quoten (E-160)
@pytest.mark.parametrize("profile", ["defensiv", "ausgeglichen", "wachstum", "offensiv"])
@pytest.mark.parametrize("split", ["risiko", "markt", "einfach", "kompakt"])
def test_quotas_hold_for_every_choice_and_tilt(
    config: AppConfig, returns: pd.DataFrame, profile: str, split: str
) -> None:
    quotas = {"Aktien": (0.0, 0.3), "Anleihen": (0.4, 0.6), "Liquidität": (0.05, 0.5)}
    chosen = with_choice(config, profile, [], split, None, quotas)
    base = profile_base(returns, chosen)
    probs = pd.Series([0.85, 0.05, 0.05, 0.05], index=list(QUADRANTS))
    target = build_target(base, chosen, probs, 1.0, None, 2.0)
    assert all(target.checks.values()), target.checks
    totals = group_totals(target.weights, chosen)
    for name, (low, high) in quotas.items():
        assert low - 1e-6 <= totals[name] <= high + 1e-6, name
    assert target.weights["bitcoin" if "bitcoin" in target.weights else "trend"] <= 0.2
    parts = target.parts[["Basis", "Overlay", *QUADRANTS]].sum(axis=1)
    assert np.allclose(parts, target.weights)


def test_quotas_change_as_little_as_possible(config: AppConfig) -> None:
    weights = pd.Series({"equity_us": 0.5, "equity_em": 0.1, "bond_corp_ig": 0.3, "gold": 0.1})
    config.base.quotas = {"Aktien": (0.0, 0.3)}
    out = apply_quotas(weights, config)
    assert out["equity_us"] / out["equity_em"] == pytest.approx(5.0)
    assert out["bond_corp_ig"] / out["gold"] == pytest.approx(3.0)
    config.base.quotas = {"Aktien": (0.0, 0.9)}
    assert apply_quotas(weights, config).equals(weights)


def test_impossible_quotas_are_refused(config: AppConfig) -> None:
    assert "mehr als 100" in str(
        quota_problem(config, {"Aktien": (0.6, 1.0), "Anleihen": (0.6, 1.0)})
    )
    every = {g: (0.0, 0.1) for g in {a.group for a in config.universe.assets.values()}}
    assert "weniger als 100" in str(quota_problem(config, every))
    with pytest.raises(ValueError, match="Unbekannte Gruppe"):
        with_choice(config, "ausgeglichen", [], "risiko", None, {"Autos": (0.0, 0.5)})


def test_currency_quota_names_the_amount_to_hedge(config: AppConfig, returns: pd.DataFrame) -> None:
    chosen = with_choice(config, "offensiv", [], "markt", None, {CURRENCY: (0.0, 0.1)})
    base = profile_base(returns, chosen)
    target = build_target(base, chosen, pd.Series(0.25, index=list(QUADRANTS)), 0.0)
    assert foreign_share(target.weights, chosen) > 0.1
    assert any("abgesichert" in n for n in target.notes)
    assert "absichern" in quota_table(target.weights, chosen)["Ergebnis"].iloc[0]


def test_quotas_are_saved_with_the_profile(config: AppConfig, tmp_path: Path) -> None:
    paths = ProjectPaths(tmp_path)
    save_profile(config, paths, "ausgeglichen", [], "risiko", None, {"Aktien": (0.0, 0.3)})
    assert apply_settings(config, paths).base.quotas == {"Aktien": (0.0, 0.3)}
    save_profile(config, paths, "ausgeglichen", [], "risiko")  # ohne Angabe bleiben sie
    assert apply_settings(config, paths).base.quotas == {"Aktien": (0.0, 0.3)}


def test_breached_quota_is_sold_first(config: AppConfig) -> None:
    config.base.quotas = {"Aktien": (0.0, 0.3)}
    target = pd.Series({"equity_us": 0.3, "bond_eur_long": 0.5, "gold": 0.2})
    held = Portfolio(pd.Series({"equity_us": 0.7, "bond_eur_long": 0.3}), 100_000.0)
    plan = trade_plan(held, target, config, ASOF)
    assert plan.urgent and "Quote überschritten" in plan.violations[0]
    assert plan.table["Neu"]["equity_us"] == pytest.approx(0.3)
    assert plan.table["ISIN"].str.len().max() == 12


# ------------------------------------------------------------- Begründung und Teilausführung
def test_quiet_reason_separates_no_signal_from_disagreement() -> None:
    assert "keine klare Richtung" in quiet_reason(0.02, 0.1, 0.10)
    text = quiet_reason(-0.29, 0.14, 0.10)
    assert "eher gegen" in text and "kaum einig" in text


def test_partly_executed_orders_leave_cash(config: AppConfig) -> None:
    target = pd.Series({"equity_us": 0.4, "bond_eur_long": 0.4, "gold": 0.2})
    held = Portfolio(pd.Series({"equity_us": 0.55, "bond_eur_long": 0.45}), 100_000.0)
    plan = trade_plan(held, target, config, ASOF)
    after, sold = partly_executed(plan, ["equity_us"])
    assert after["cash"] == pytest.approx(0.15) and sold == pytest.approx(0.15)
    assert after["gold"] == 0 and after.sum() == pytest.approx(1.0)
    with pytest.raises(PortfolioError, match="Verkäufe"):
        partly_executed(plan, ["gold"])


def test_next_step_is_never_in_the_past(config: AppConfig) -> None:
    target = pd.Series({"equity_us": 0.2, "bond_eur_long": 0.8})
    held = Portfolio(pd.Series({"equity_us": 0.8, "bond_eur_long": 0.2}), 100_000.0)
    held.trades = [{"quartal": "2026-12-31", "verkauft": 0.2}]
    plan = trade_plan(held, target, config, pd.Timestamp("2026-12-31"))
    assert not plan.needed and "31.03.2027" in plan.message


# --------------------------------------------------------------------- auffällige Kurse (E-163)
def test_bad_price_blocks_until_confirmed(returns: pd.DataFrame, tmp_path: Path) -> None:
    calm = returns.iloc[-80:].clip(-0.05, 0.05)
    assert suspicious_returns(calm) == []
    bad = calm.copy()
    bad.iloc[-20, 11] = 9.0
    found = suspicious_returns(bad)
    assert [x.blocking for x in found] == [True]
    paths = ProjectPaths(tmp_path)
    confirm_price(paths, found[0].key)
    assert suspicious_returns(bad, confirmed=read_confirmed_prices(paths)) == []
    small = calm.copy()
    small.iloc[-20, 11], small.iloc[-19, 11] = 0.25, 1 / 1.25 - 1  # Tippfehler, dann zurück
    assert [x.blocking for x in suspicious_returns(small)] == [False]
    old = calm.copy()
    old.iloc[2, 11] = 9.0  # außerhalb des Fensters
    assert suspicious_returns(old) == []


def test_currency_mixup_is_found() -> None:
    """Fall CBUX.DE: 15 Monate lang Dollarkurse unter der Angabe Euro (E-164)."""
    rng = np.random.default_rng(3)
    days = pd.bdate_range("2023-03-01", "2025-12-31")
    prices = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.006, len(days))), days)
    rate = pd.Series(np.linspace(1.07, 1.17, len(days)), days)
    assert currency_switches(prices, rate) == []
    wrong = prices.copy()
    mixed = (days >= "2024-03-13") & (days <= "2025-06-18")
    wrong[mixed] *= rate[mixed]
    found = [str(day.date()) for day, _ in currency_switches(wrong, rate)]
    assert found == ["2024-03-13", "2025-06-19"]
    crash = prices.pct_change().fillna(0.0)
    crash.iloc[300:306] = [-0.05, 0.04, -0.10, 0.06, -0.07, 0.05]  # echte Krise: alles schwankt
    assert currency_switches((1 + crash).cumprod() * 100, rate) == []


def _monthly(count: int, end: str = "2026-11-30") -> list[tuple[str, str]]:
    days = pd.date_range(end=end, periods=count, freq="ME")
    return [(f"{d:%d.%m.%Y}", f"{100 + i * 0.3:.2f}".replace(".", ",")) for i, d in enumerate(days)]


def test_upload_reads_windows_files_and_lists_unknown(config: AppConfig, tmp_path: Path) -> None:
    rows = ["Datum;ISIN;Kurs;Währung"]
    for day, price in _monthly(61):
        rows += [f"{day};DE000A0S9GB0;{price};EUR", f"{day};DE0000000001;{price};EUR"]
    found, notes = save_upload(config, tmp_path, "bank.csv", "\n".join(rows).encode("cp1252"))
    assert found == ["gold"]
    assert "DE0000000001" in notes[0]


@pytest.mark.parametrize("title", ["Gold EUR", "Gold (EUR)", "gold;", "GOLD [eur]"])
def test_upload_accepts_usual_headings(config: AppConfig, tmp_path: Path, title: str) -> None:
    text = "\n".join([f"Datum;{title.rstrip(';')}", *(";".join(r) for r in _monthly(61))])
    if "eur" not in title.lower():
        with pytest.raises(OwnFileError, match="Währung"):
            save_upload(config, tmp_path, "alle.csv", text.encode())
        return
    assert save_upload(config, tmp_path, "alle.csv", text.encode()) == (["gold"], [])


def test_upload_warns_about_doubtful_series(config: AppConfig, tmp_path: Path) -> None:
    rows = _monthly(40)
    rows[30] = (rows[30][0], "1.090,00")
    del rows[10]
    text = "\n".join(["Datum;gold EUR", *(";".join(r) for r in rows)]).encode()
    _, notes = save_upload(config, tmp_path, "alle.csv", text)
    shown = " ".join(notes)
    assert "fehlen Monate" in shown and "nur 39" in shown and "Stimmt der Kurs" in shown
    late = "\n".join(["Datum;gold EUR", *(";".join(r) for r in _monthly(61, "2027-06-30"))])
    with pytest.raises(OwnFileError, match="Zukunft"):
        save_upload(config, tmp_path, "alle.csv", late.encode())
    kept = read_own(tmp_path, "gold", {"gold": "gold"})
    assert kept is not None and len(kept[0]) == 39, "die alte Datei bleibt"
