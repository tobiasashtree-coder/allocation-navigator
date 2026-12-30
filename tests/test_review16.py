"""Befunde der sechzehnten unabhängigen Prüfung (E-200 bis E-205)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from navigator.allocation.base import (
    WORLD,
    base_allocation,
    profile_base,
    risk_contributions,
)
from navigator.allocation.flows import flow_orders, flow_plan
from navigator.allocation.portfolio import (
    RESERVE,
    Portfolio,
    quota_breaches,
    read_portfolio,
    trade_plan,
    write_portfolio,
)
from navigator.allocation.quotas import group_bounds, group_totals, hedge_plan
from navigator.config import AppConfig, load_config
from navigator.data.own import US_EQUITY, OwnFileError, save_daily
from navigator.data.pipeline import prune_snapshots

CONFIG = Path(__file__).parents[1] / "config"
ASOF = pd.Timestamp("2026-11-30")


@pytest.fixture
def own() -> AppConfig:
    return load_config(CONFIG).model_copy(deep=True)


@pytest.fixture(scope="module")
def returns() -> pd.DataFrame:
    config = load_config(CONFIG)
    names = list(config.universe.enabled_assets())
    rng = np.random.default_rng(16)
    size = np.linspace(0.005, 0.05, len(names))
    common = rng.normal(0, 0.01, (90, 1))
    data = common + rng.normal(0.003, 1.0, (90, len(names))) * size
    frame = pd.DataFrame(
        data, columns=names, index=pd.date_range("2019-06-30", periods=90, freq="ME")
    )
    frame["cash"] = 0.001
    return frame


def _random_portfolio(rng: np.random.Generator, config: AppConfig, world: float) -> Portfolio:
    names = list(config.universe.enabled_assets())
    rest = pd.Series(rng.dirichlet(np.full(len(names), 0.4)), index=names) * (1 - world)
    mix = pd.Series(config.base.equity_mix, dtype=float)
    return Portfolio(rest.add(world * mix / mix.sum(), fill_value=0.0), 100_000.0, world=world)


# ------------------------------------------------------------------ Zahlungen und Quoten (E-200)
@pytest.mark.parametrize("amount", [-2_000.0, -30_000.0, 2_000.0, 40_000.0])
@pytest.mark.parametrize("split", ["risiko", "kompakt"])
def test_flow_never_worsens_a_broken_quota(
    own: AppConfig, returns: pd.DataFrame, amount: float, split: str
) -> None:
    own.base.equity_split = split  # type: ignore[assignment]
    own.base.quotas = {"Aktien": (0.0, 0.20), "Anleihen": (0.30, 1.0), "Liquidität": (0.05, 1.0)}
    target = profile_base(returns, own).weights
    rng = np.random.default_rng(5)
    healed = 0
    for i in range(120):
        held = _random_portfolio(rng, own, 0.4 if i % 2 else 0.0)
        table = flow_orders(held, target, amount, own)
        assert float(table["Betrag"].sum()) == pytest.approx(amount, abs=0.01)
        assert (np.sign(table["Betrag"]) * np.sign(amount) >= 0).all()
        assert (table["Neu"] >= -1e-9).all()
        final = table["Neu"].copy()
        kinds = {k: a.group for k, a in own.universe.assets.items()} | {WORLD: "Aktien"}
        after = final.groupby([kinds[str(a)] for a in final.index]).sum()
        before = group_totals(held.weights, own)
        for name, (low, high) in group_bounds(own).items():
            was, now = float(before.get(name, 0.0)), float(after.get(name, 0.0))
            if amount < 0:  # über dem Maximum: nicht schlimmer; sonst eingehalten
                assert now <= max(was, high) + 1e-6, (name, was, now)
            else:
                assert now >= min(was, low) - 1e-6, (name, was, now)
            healed += (was > high or was < low) and low - 1e-6 <= now <= high + 1e-6
    assert healed > 0 or abs(amount) < 5_000


def test_flow_serves_the_exclusion_first(own: AppConfig, returns: pd.DataFrame) -> None:
    own.base.exclude = ["gold"]
    target = profile_base(returns, own).weights
    weights = (target * 0.8).add(pd.Series({"gold": 0.2}), fill_value=0.0)
    table = flow_orders(Portfolio(weights, 100_000.0), target, -10_000.0, own)
    assert float(table.loc["gold", "Betrag"]) == pytest.approx(-10_000.0)


def test_flow_plan_names_what_stays_broken(own: AppConfig, returns: pd.DataFrame) -> None:
    own.base.quotas = {"Aktien": (0.0, 0.10)}
    target = profile_base(returns, own).weights
    weights = pd.Series({"equity_us": 0.4, "bond_eur_long": 0.6})
    small = flow_plan(Portfolio(weights, 100_000.0), target, -1_000.0, own)
    assert small.breaches and "Aktien" in small.breaches[0]
    large = flow_plan(Portfolio(weights, 100_000.0), target, -35_000.0, own)
    assert not large.breaches and any("Quoten eingehalten" in n for n in large.notes)


@pytest.mark.parametrize("split", ["risiko", "kompakt"])
@pytest.mark.parametrize("amount", [-15_000.0, 15_000.0])
def test_payment_and_rebalancing_in_one_list(
    own: AppConfig, returns: pd.DataFrame, amount: float, split: str
) -> None:
    own.base.equity_split = split  # type: ignore[assignment]
    own.base.quotas = {"Aktien": (0.0, 0.30)}
    target = profile_base(returns, own).weights
    rng = np.random.default_rng(8)
    for i in range(40):
        held = _random_portfolio(rng, own, 0.4 if i % 2 else 0.0)
        plan = flow_plan(held, target, amount, own, ASOF)
        assert float(plan.table["Betrag"].sum()) == pytest.approx(amount, abs=0.01)
        assert float(plan.table["Neu"].sum()) == pytest.approx(1.0)
        assert (plan.table["Neu"] >= -1e-9).all()
        assert not plan.breaches, "die Umschichtung heilt verletzte Quoten vollständig"
        assert plan.sold >= 0


# ------------------------------------------------------------------------- Notreserve (E-201)
@pytest.mark.parametrize("percent", [False, True])
def test_reserve_never_enters_weights_or_orders(
    own: AppConfig, returns: pd.DataFrame, tmp_path: Path, percent: bool
) -> None:
    path = tmp_path / "portfolio.csv"
    unit = 1.0 if percent else 1_000.0
    values = {"equity_us": 60 * unit, "cash": 20 * unit, RESERVE: 20 * unit}
    write_portfolio(path, values, own)
    held = read_portfolio(path, own)
    assert RESERVE not in held.weights.index
    assert float(held.weights["equity_us"]) == pytest.approx(0.75)
    assert held.reserve == pytest.approx(20 * unit) and held.scale == pytest.approx(80 * unit)
    assert held.total == (None if percent else pytest.approx(80_000.0))
    plan = trade_plan(held, profile_base(returns, own).weights, own, ASOF)
    assert not plan.table["Klasse"].str.contains("reserve", case=False).any()


def test_only_a_reserve_is_an_empty_portfolio(own: AppConfig, tmp_path: Path) -> None:
    path = tmp_path / "portfolio.csv"
    write_portfolio(path, {RESERVE: 5_000.0}, own)
    with pytest.raises(ValueError, match="leer"):
        read_portfolio(path, own)


# ------------------------------------------------------------------------------ Meldungen (K2, K3)
def test_messages_do_not_contradict_each_other(own: AppConfig, returns: pd.DataFrame) -> None:
    from navigator.allocation.holding import holding_risk

    own.base.profile = "defensiv"
    own.base.quotas = {"Aktien": (0.0, 0.20)}
    target = profile_base(returns, own).weights
    names = [a for a in target.index if a != "cash"][-3:]
    weights = pd.Series({"equity_us": 0.4} | dict.fromkeys(names, 0.2))
    risk = holding_risk(weights, target, returns, own)
    assert risk is not None and risk.too_high
    day = pd.Timestamp("2026-10-31")
    plan = trade_plan(Portfolio(weights, 100_000.0), target, own, day, risk)
    assert (
        "deutlich riskanter" in plan.message and "hat bis zum Quartalsende Zeit" not in plan.message
    )
    own.base.outputs["at_once"] = "2026-12-31"
    broken = Portfolio(weights, 100_000.0, trades_broken="umschichtungen.json")
    text = trade_plan(broken, target, own, day, risk).message
    assert "auf einmal ans Ziel" not in text and "Pflichtverkäufe" in text


# ------------------------------------------------------------------------------- Kleines
def test_old_snapshots_are_removed(tmp_path: Path) -> None:
    def folder(name: str, manifest: bool = True) -> None:
        (tmp_path / name).mkdir()
        if manifest:
            (tmp_path / name / "manifest.json").write_text(json.dumps({}), "utf-8")

    for year in (2025, 2026):
        for month in range(1, 13):
            folder(f"{year}{month:02d}28T060000Z_0123abcd")
    folder("eigene Sicherung")
    folder("20200101T060000Z_0123abcd", manifest=False)
    gone = prune_snapshots(tmp_path)
    left = sorted(p.name for p in tmp_path.iterdir())
    assert len(gone) == 11 and "20251228T060000Z_0123abcd" in left  # letzter Stand des Jahres
    assert sum(n.startswith("2026") for n in left) == 12
    assert {"eigene Sicherung", "20200101T060000Z_0123abcd"} <= set(left)


def test_daily_values_upload(own: AppConfig, tmp_path: Path) -> None:
    days = pd.bdate_range("2020-01-01", "2026-11-30")
    good = "Datum;USD\n" + "\n".join(f"{d:%d.%m.%Y};{100 + i / 10:.1f}" for i, d in enumerate(days))
    text = save_daily(own, tmp_path, good.replace(".0\n", ",0\n").encode())
    assert "30.11.2026" in text and list(tmp_path.rglob(f"{US_EQUITY}.csv"))
    months = pd.date_range("2015-01-31", "2026-11-30", freq="ME")
    monthly = "Datum;USD\n" + "\n".join(f"{d:%d.%m.%Y};{100 + i}" for i, d in enumerate(months))
    with pytest.raises(OwnFileError, match="Tageswerte"):
        save_daily(own, tmp_path, monthly.encode())


def test_hedging_prefers_common_share_classes(own: AppConfig) -> None:
    weights = pd.Series({"equity_em": 0.3, "equity_us": 0.1, "cash": 0.6})
    assert hedge_plan(weights, 0.05, own) == "Aktien USA 5,0 %"
    text = hedge_plan(weights, 0.2, own)
    assert text.startswith("Aktien USA 10,0 %") and "sind selten" in text


def test_split_doubles_halves_the_risk_within_a_basket(
    own: AppConfig, returns: pd.DataFrame
) -> None:
    plain = base_allocation(returns, own)
    own.base.split_doubles = True
    halved = base_allocation(returns, own)
    for name, members in halved.basket_members.items():
        cov = halved.cov.loc[members.index, members.index]
        risk = risk_contributions(members, cov)
        count = [sum(a in b for b in own.base.baskets.values()) for a in members.index]
        want = 1.0 / np.array(count)
        assert risk.to_numpy() == pytest.approx(want / want.sum(), abs=1e-3), name
    doubles = ["equity_em", "bond_high_yield", "gold", "infrastructure"]
    assert halved.weights[doubles].sum() < plain.weights[doubles].sum()


def test_breaches_of_a_clean_portfolio(own: AppConfig, returns: pd.DataFrame) -> None:
    own.base.quotas = {"Aktien": (0.0, 0.20)}
    assert quota_breaches(profile_base(returns, own).weights, own) == []


def test_risk_parity_is_solved_to_machine_precision() -> None:
    from navigator.allocation.base import erc_weights

    rng = np.random.default_rng(2)
    for n in (2, 5, 9):
        x = rng.normal(size=(80, n)) * np.linspace(0.005, 0.06, n)
        cov = np.cov(x, rowvar=False) * 12
        w = erc_weights(cov)
        risk = w * (cov @ w)
        assert np.ptp(risk / risk.sum()) < 1e-10
        order = rng.permutation(n)
        assert erc_weights(cov[np.ix_(order, order)]) == pytest.approx(w[order], abs=1e-12)
