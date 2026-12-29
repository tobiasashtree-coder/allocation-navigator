"""Befunde der zweiten Benotung (E-122 bis E-128)."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from navigator.allocation.base import BaseAllocation, split_equity, with_profile
from navigator.allocation.portfolio import Portfolio, trade_plan
from navigator.config import AppConfig, IndicatorDefaults
from navigator.data.cache import SeriesCache
from navigator.data.pipeline import update_data
from navigator.data.providers.base import SeriesNotFoundError
from navigator.features.debt_stress import component_history
from navigator.features.scores import seasonal_share, transform
from navigator.paths import ProjectPaths
from navigator.regimes.compare import describe
from navigator.settings import profile_text, variant_level


def _price_level(seasonal: float, months: int = 400) -> pd.Series:
    """Preisniveau mit 2 % Inflation, langsamem Zyklus und festem Saisonmuster."""
    index = pd.period_range("1990-01", periods=months, freq="M")
    t = np.arange(months)
    cycle = 0.001 * np.sin(2 * np.pi * t / 75)
    level = np.exp(np.cumsum(0.02 / 12 + cycle))
    pattern = seasonal * np.sin(2 * np.pi * index.month / 12)
    return pd.Series(level * np.exp(pattern), index=index)


def test_core_inflation_of_the_euro_area_ignores_the_season(config: AppConfig) -> None:
    indicator = config.indicators.indicators["ea_core_hicp"]
    assert indicator.change == "yoy_momentum"
    z = transform(_price_level(0.01), indicator, IndicatorDefaults())
    z.index = z.index.to_timestamp()
    assert seasonal_share(z) < 0.05
    old = transform(
        _price_level(0.01),
        indicator.model_copy(update={"change": "core_momentum"}),
        IndicatorDefaults(),
    )
    old.index = old.index.to_timestamp()
    assert seasonal_share(old) > 0.8, "die frühere Formel maß die Jahreszeit"


def test_yoy_momentum_uses_no_later_data(config: AppConfig) -> None:
    indicator = config.indicators.indicators["ea_core_hicp"]
    x = _price_level(0.01)
    changed = x.copy()
    changed.iloc[300:] *= 1.5
    before = transform(x, indicator, IndicatorDefaults())
    after = transform(changed, indicator, IndicatorDefaults())
    pd.testing.assert_series_equal(before.iloc[:300], after.iloc[:300])


def test_credit_spread_counts_once(config: AppConfig) -> None:
    hmm = config.regime_map.hmm
    assert "credit_spread_change_6m" in hmm.market_features
    assert "us_credit_spread" not in hmm.indicator_features


def test_reasons_are_worded_by_size_and_direction() -> None:
    spread = "credit_spread_change_6m"
    assert describe(spread, 0.1, {}) == "Kreditspreads (kaum verändert)"
    assert describe(spread, 0.8, {}) == "Kreditspreads (gestiegen)"
    jobs = {"u": "Arbeitslosenquote USA (invertiert)"}
    assert describe("u", 1.4, jobs) == "Arbeitslosenquote USA (deutlich niedriger als üblich)"


def test_equity_split_keeps_the_equity_share(config: AppConfig) -> None:
    weights = pd.Series(
        {"equity_us": 0.02, "equity_europe": 0.02, "equity_japan": 0.02, "equity_em": 0.08}
        | {"gold": 0.86}
    )
    assert split_equity(weights, config) is weights
    custom = config.model_copy(deep=True)
    custom.base.equity_split = "markt"
    out = split_equity(weights, custom)
    assert out.sum() == pytest.approx(1.0) and out["gold"] == pytest.approx(0.86)
    assert out["equity_us"] == pytest.approx(0.14 * 0.62)


def test_all_cash_portfolio_is_called_new_investment(config: AppConfig) -> None:
    portfolio = Portfolio(pd.Series({"cash": 1.0}), 100_000.0)
    target = pd.Series({"equity_us": 0.5, "gold": 0.5})
    plan = trade_plan(portfolio, target, config, pd.Timestamp("2026-11-30"))
    assert "Neuanlage aus dem Geldmarkt" in plan.message


def _years(values: list[float], start: int = 2000) -> pd.Series:
    index = pd.date_range(f"{start}-12-31", periods=len(values), freq="YE")
    return pd.Series(values, index=index)


def test_debt_components_without_the_imf() -> None:
    n = 24
    data = {
        "debt_fred": _years([60.0 + i for i in range(n)]),
        "interest_us": _years([3.0] * n),
        "revenue_us": _years([15.0] * n),
        "net_lending_us": _years([-5.0] * n),
        "credit_private": _years([100.0 + i for i in range(n)]),
    }
    out = component_history(data)
    last = out.iloc[-1]
    assert last["interest_revenue"] == pytest.approx(20.0)
    assert last["primary_deficit"] == pytest.approx(2.0)  # Defizit 5, davon 3 Zinsen
    assert last["private_credit_gap"] == pytest.approx(7.0)  # 15-Jahres-Mittel liegt 7 tiefer
    # Zins und Einnahmen verschiedener Quellen werden nie vermischt
    mixed = component_history(
        {"interest_us": data["interest_us"], "revenue_gov": data["revenue_us"]}
    )
    assert "interest_revenue" not in mixed


def test_refusing_source_is_not_asked_again(config: AppConfig, tmp_path: Path) -> None:
    """Lehnt eine Quelle ab, bleibt sie für den Rest des Laufs in Ruhe."""
    from navigator.data.pipeline import make_providers

    shutil.copytree(Path(__file__).parents[1] / "config", tmp_path / "config")
    paths = ProjectPaths(tmp_path, demo=True)
    providers = make_providers(config, paths)
    calls: list[str] = []
    blocked = providers["imf"]

    def refuse(request: object) -> pd.DataFrame:
        calls.append(str(request))
        raise SeriesNotFoundError("imf: nicht abrufbar (HTTP 403 für …)")

    blocked.fetch_series = refuse  # type: ignore[method-assign,assignment]
    results = update_data(config, paths, providers, only="debt.", snapshot=False)
    imf = [r for r in results if "imf" in r.message]
    assert len(calls) <= 10 < len(imf)
    assert any("nicht weiter versucht" in r.message for r in imf)


def test_cache_keeps_series_with_dotted_keys_apart(tmp_path: Path) -> None:
    """Schlüssel, die sich nur nach dem letzten Punkt unterscheiden, teilen keine Datei (E-129)."""
    cache = SeriesCache(tmp_path)
    keys = [f"gov_10a_main/A.PC_GDP.S13.D41PAY.{c}" for c in ("DE", "FR", "IT")]
    assert len({cache._paths("eurostat", k)[0] for k in keys}) == 3


def test_reports_name_the_profile(config: AppConfig) -> None:
    custom = config.model_copy(deep=True)
    custom.base.profile, custom.base.exclude = "offensiv", ["bitcoin"]
    custom.base.equity_split = "markt"
    assert profile_text(custom) == "Offensiv ohne Bitcoin, Aktienregionen nach Marktgröße"
    assert variant_level(custom, "ab") == "Zurückhaltend"
    assert variant_level(custom, "ohne") == "Ohne"


def test_simple_plan_keeps_the_groups(config: AppConfig) -> None:
    """Zusammenlegen ändert die Anteile der Gruppen nicht (E-130)."""
    names = [a for a in config.universe.enabled_assets() if a != "cash"]
    raw = pd.Series(np.linspace(0.01, 0.11, len(names)), index=names)
    core = BaseAllocation(
        raw / raw.sum(), pd.DataFrame(np.eye(len(names)) * 0.01, names, names), 0.0, pd.Series(), {}
    )
    custom = config.model_copy(deep=True)
    custom.base.equity_split = "einfach"
    out = with_profile(core, custom).weights
    group = {k: a.group for k, a in config.universe.assets.items()}
    before, after = core.weights.groupby(group).sum(), out.groupby(group).sum()
    np.testing.assert_allclose(after[before.index], before)
    assert len(out) < len(names) and "equity_us" in out.index
    counts = out.index.map(group).value_counts()
    assert all(w >= 0.03 - 1e-12 or counts[group[a]] == 1 for a, w in out.items())
