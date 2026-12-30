"""Anlegerprofile, Ausschlüsse, Mindestaufträge und Beispielfonds (E-116 bis E-118)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from navigator.allocation.base import base_allocation, market_mix, profile_base, without_cash
from navigator.allocation.chain import build_target
from navigator.allocation.portfolio import drop_small_trades
from navigator.allocation.profile import expected_range, profile_statistics, suggest_profile
from navigator.backtest.engine import Decider, Inputs
from navigator.config import QUADRANTS, AppConfig
from navigator.paths import ProjectPaths
from navigator.settings import (
    apply_settings,
    check_exclusions,
    level_variant,
    save_level,
    save_profile,
    settings_file,
)


@pytest.fixture(scope="module")
def returns(config: AppConfig) -> pd.DataFrame:
    rng = np.random.default_rng(5)
    index = pd.date_range("2000-01-31", periods=180, freq="ME")
    assets = config.universe.enabled_assets()
    vol = {a: 0.045 if a.startswith("equity") else 0.02 for a in assets} | {"cash": 0.0}
    frame = pd.DataFrame({a: rng.normal(0.003, vol[a], len(index)) for a in assets}, index=index)
    return frame.assign(cash=0.002)


def _with(config: AppConfig, profile: str, exclude: list[str] | None = None) -> AppConfig:
    out = config.model_copy(deep=True)
    out.base.profile = profile
    out.base.exclude = exclude or []
    return out


def test_default_profile_is_the_pure_base(config: AppConfig, returns: pd.DataFrame) -> None:
    pure = base_allocation(returns, config)
    pd.testing.assert_series_equal(profile_base(returns, config).weights, pure.weights)


def test_profiles_mix_base_equity_and_cash(config: AppConfig, returns: pd.DataFrame) -> None:
    pure = base_allocation(returns, config).weights
    equity = [a for a in pure.index if a.startswith("equity")]
    for key, profile in config.base.profiles.items():
        w = profile_base(returns, _with(config, key)).weights
        assert w.sum() == pytest.approx(1.0)
        assert w.get("cash", 0.0) == pytest.approx(profile.cash)
        want = profile.core * pure[equity].sum() + profile.equity
        assert w[equity].sum() == pytest.approx(want)
    shares = [
        profile_base(returns, _with(config, k)).weights.reindex(equity).sum()
        for k in ("defensiv", "ausgeglichen", "wachstum", "offensiv")
    ]
    assert shares == sorted(shares)


def test_cash_share_stays_fixed_when_tilting(config: AppConfig, returns: pd.DataFrame) -> None:
    cfg = _with(config, "defensiv")
    base = profile_base(returns, cfg)
    sure = pd.Series([0.0, 0.0, 0.0, 1.0], index=list(QUADRANTS))
    target = build_target(base, cfg, sure, 1.0)
    assert target.weights["cash"] == pytest.approx(0.4)
    assert target.active.abs().sum() > 0.01
    assert all(target.checks.values())
    assert without_cash(base).weights.sum() == pytest.approx(1.0)


def test_exclusions_remove_assets(config: AppConfig, returns: pd.DataFrame) -> None:
    cfg = _with(config, "wachstum", ["bitcoin", "equity_japan"])
    w = profile_base(returns, cfg).weights
    assert "bitcoin" not in w.index and "equity_japan" not in w.index
    assert w.sum() == pytest.approx(1.0)
    assert check_exclusions(config, "wachstum", ["bitcoin"]) is None
    assert check_exclusions(config, "wachstum", list(config.base.equity_mix)) is not None
    assert "Umfeld" in str(
        check_exclusions(config, "defensiv", config.base.baskets["deflationary_bust"])
    )


@pytest.mark.parametrize("profile", ["defensiv", "wachstum", "offensiv"])
def test_backtest_uses_the_same_base_and_no_future(
    config: AppConfig, returns: pd.DataFrame, profile: str
) -> None:
    """Basis im Backtest = Basis der Empfehlung; spätere Renditen ändern nichts."""
    cfg = _with(config, profile, ["bitcoin"])
    t = returns.index[120]
    empty = pd.Series(dtype="float64")
    changed = returns.copy()
    changed.loc[changed.index > t] = 0.3
    first = Decider(cfg, Inputs(returns, {}, empty, empty)).static_base(t)
    second = Decider(cfg, Inputs(changed, {}, empty, empty)).static_base(t)
    pd.testing.assert_series_equal(first, second)
    known = returns[returns.index <= t]
    past = cfg.model_copy(deep=True)
    past.base.equity_mix = market_mix(known, cfg)  # damalige Marktgewichte (E-159)
    now = profile_base(known, past).weights
    np.testing.assert_allclose(first.to_numpy(), now.reindex(first.index).to_numpy(), atol=1e-12)


def test_statistics() -> None:
    index = pd.date_range("2020-01-31", periods=24, freq="ME")
    r = pd.Series([0.1, -0.2, *[0.05] * 22], index=index)
    out = profile_statistics(r, pd.Series(0.0, index=index))
    assert out["Größter Verlust"] == pytest.approx(-0.2)
    assert out["Längste Durststrecke (Monate)"] == 5  # 1,1 · 0,8 · 1,05^5 > 1,1
    low, high = expected_range(0.04, 0.02)
    assert (low, high) == pytest.approx((0.0375, 0.0575))  # nach 0,25 % Fondskosten


def test_suggestion_respects_limits(config: AppConfig) -> None:
    stats = pd.DataFrame(
        {
            "Größter Verlust": [-0.06, -0.10, -0.25, -0.40],
            "Vorsprung vor Geldmarkt": [0.02, 0.03, 0.04, 0.05],
            "Volatilität": [0.03, 0.06, 0.09, 0.13],
        },
        index=list(config.base.profiles),
    )

    def ask(loss: float, wanted: float, years: int) -> tuple[str | None, str]:
        s = suggest_profile(config, stats, loss, wanted, years, 0.02)
        return s.profile, s.conflict

    assert ask(0.60, 0.10, 20)[0] == "offensiv"
    assert ask(0.35, 0.10, 20)[0] == "wachstum", "0,25 mal 1,25 liegt unter 35 %"
    assert ask(0.30, 0.10, 20)[0] == "ausgeglichen", "Verlustgrenze geht vor Renditewunsch"
    assert "Renditewunsch" in ask(0.30, 0.10, 20)[1]
    assert ask(0.60, 0.02, 20)[0] == "defensiv", "nicht mehr Risiko als nötig"
    assert ask(0.60, 0.10, 5)[0] == "ausgeglichen", "Anlagedauer begrenzt"
    assert ask(0.05, 0.10, 20)[0] is None and ask(0.60, 0.0, 1)[0] is None


def test_small_trades_are_dropped_and_balanced() -> None:
    delta = np.array([0.05, 0.002, -0.03, -0.021, -0.001])
    current, caps = np.full(5, 0.2), np.ones(5)
    out = drop_small_trades(delta, current, caps, 0.005)
    assert out.sum() == pytest.approx(0.0) and out[1] == out[4] == 0
    assert (np.abs(out) <= np.abs(delta) + 1e-12).all()
    forced = drop_small_trades(delta, current, np.array([1, 1, 1, 1, 0.1]), 0.005)
    assert forced[4] < 0, "Verkauf über der Obergrenze bleibt"
    only = np.array([0.004, -0.004])
    np.testing.assert_array_equal(drop_small_trades(only, only * 0 + 0.5, np.ones(2), 0.005), only)


def test_settings_keep_each_other(config: AppConfig, tmp_path: object) -> None:
    paths = ProjectPaths(tmp_path)  # type: ignore[arg-type]
    save_level(config, paths, "ohne")
    save_profile(config, paths, "wachstum", ["bitcoin"])
    out = apply_settings(config, paths)
    assert out.base.outputs["main_variant"] == "ohne" == level_variant(config, "ohne")
    assert out.base.profile == "wachstum" and out.base.exclude == ["bitcoin"]
    assert config.base.profile == "ausgeglichen" and config.base.exclude == []
    with pytest.raises(ValueError, match="unbekanntes Profil"):
        save_profile(config, paths, "riskant", [])
    text = '{"profil": 3, "ausschluss": ["cash", "gibtsnicht", 7]}'
    settings_file(paths).write_text(text, encoding="utf-8")
    assert apply_settings(config, paths) is config


def test_every_asset_has_a_valid_fund_example(config: AppConfig) -> None:
    seen = set()
    for key in config.universe.enabled_assets():
        example = config.universe.assets[key].example
        assert example is not None, key
        digits = "".join(str(int(c, 36)) for c in example.isin[:-1])
        total = 0
        for i, c in enumerate(reversed(digits)):
            n = int(c) * (2 if i % 2 == 0 else 1)
            total += n // 10 + n % 10
        assert (10 - total % 10) % 10 == int(example.isin[-1]), example.isin
        seen.add(example.isin)
    assert len(seen) == len(config.universe.enabled_assets())
