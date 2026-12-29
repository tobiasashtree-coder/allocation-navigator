"""Empfehlungskette: Basis, Regime-Tilt, Zerlegung, Ampel, Diagnose, Look-ahead."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from navigator.allocation.base import base_allocation, erc_weights, ledoit_wolf, risk_contributions
from navigator.allocation.chain import build_target, explain, lights
from navigator.allocation.engine import black_litterman, optimizer_check
from navigator.allocation.overlay import apply_overlay
from navigator.allocation.recommend import run_recommendation
from navigator.config import QUADRANTS, AppConfig


def _returns(config: AppConfig, months: int = 120, seed: int = 3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    assets = list(config.universe.enabled_assets())
    vols = rng.uniform(0.01, 0.06, size=len(assets))
    factor = rng.normal(0, 0.02, size=(months, 1))
    data = rng.normal(0.004, 1.0, size=(months, len(assets))) * vols + factor * 0.5
    frame = pd.DataFrame(
        data, index=pd.date_range("2015-01-31", periods=months, freq="ME"), columns=assets
    )
    frame["cash"] = 0.001
    return frame


def _probs(index: pd.DatetimeIndex, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    raw = rng.dirichlet(np.ones(4), size=len(index))
    return pd.DataFrame(raw, index=index, columns=[f"p_{q}" for q in QUADRANTS])


def test_erc_gives_equal_risk_contributions() -> None:
    rng = np.random.default_rng(0)
    a = rng.normal(size=(5, 5))
    cov = a @ a.T + np.eye(5) * 0.5
    w = erc_weights(cov)
    rc = w * (cov @ w)
    assert w.sum() == pytest.approx(1.0)
    assert np.allclose(rc / rc.sum(), 0.2, atol=1e-5)


def test_ledoit_wolf_shrinks_and_stays_positive_definite() -> None:
    rng = np.random.default_rng(1)
    x = rng.normal(size=(40, 10))
    matrix, delta = ledoit_wolf(x, np.ones(40))
    assert 0.0 <= delta <= 1.0
    assert np.linalg.eigvalsh(matrix).min() > 0


def test_base_allocation_respects_caps_and_excludes_cash(config: AppConfig) -> None:
    base = base_allocation(_returns(config), config)
    assert base.weights.sum() == pytest.approx(1.0)
    assert "cash" not in base.weights.index
    assert base.weights["bitcoin"] <= 0.03 + 1e-9
    assert (base.weights >= 0).all()
    assert risk_contributions(base.weights, base.cov).sum() == pytest.approx(1.0)
    assert base.basket_weights.sum() == pytest.approx(1.0)


def test_black_litterman_without_views_returns_prior(config: AppConfig) -> None:
    base = base_allocation(_returns(config), config)
    bl = black_litterman(base, config, None, 0.5, None)
    pd.testing.assert_series_equal(bl.prior, bl.posterior)


def test_stronger_conviction_moves_posterior_further(config: AppConfig) -> None:
    base = base_allocation(_returns(config), config)
    view = pd.Series(0.05, index=base.cov.index)
    low = black_litterman(base, config, view, 0.1, None)
    high = black_litterman(base, config, view, 0.9, None)
    dist_low = float(((low.posterior - view) ** 2).sum())
    dist_high = float(((high.posterior - view) ** 2).sum())
    assert dist_high < dist_low


def test_optimizer_without_view_stays_at_base(config: AppConfig) -> None:
    base = base_allocation(_returns(config), config)
    check = optimizer_check(black_litterman(base, config, None, 0.5, None), base, config, 5)
    np.testing.assert_allclose(
        check.weights.to_numpy(), base.weights.reindex(check.weights.index).to_numpy(), atol=1e-3
    )


def _certain(quadrant: str) -> pd.Series:
    return pd.Series({q: float(q == quadrant) for q in QUADRANTS})


NEUTRAL = pd.Series(0.25, index=list(QUADRANTS))


def test_no_view_or_no_conviction_gives_the_base(config: AppConfig) -> None:
    base = base_allocation(_returns(config), config)
    for probs, conviction in ((NEUTRAL, 1.0), (_certain("stagflation"), 0.0)):
        target = build_target(base, config, probs, conviction)
        assert target.active.abs().max() < 1e-12
        assert set(lights(target, config)) == {"gelb"}


@pytest.mark.parametrize("quadrant", list(QUADRANTS))
def test_clear_regime_moves_weights_in_the_assumed_direction(
    config: AppConfig, quadrant: str
) -> None:
    """Ein klares Regime ergibt spürbare Abweichungen, deren Vorzeichen zur Annahme passt."""
    base = base_allocation(_returns(config), config)
    probs = _certain(quadrant)
    target = build_target(base, config, probs, 1.0)
    assert 0.5 * target.active.abs().sum() > 0.05
    assert target.active.sum() == pytest.approx(0.0, abs=1e-12)
    assert all(target.checks.values()), target.checks
    assert target.tracking_error <= 0.03 + 1e-9
    small = set(config.base.outputs["tilts"]["small_classes"])
    light = lights(target, config)
    text = explain(target, light, probs, config, None)
    for asset, active in target.active.items():
        assert active * target.signal[asset] >= -1e-12, f"{asset}: Richtung widerspricht Signal"
        assert abs(active) <= (0.05 if asset in small else 0.10) + 1e-9
        head = {"grün": "Übergewichtet", "rot": "Untergewichtet", "gelb": "Nahe an der Basis"}
        assert text[asset].startswith(head[light[asset]])
        if light[asset] == "grün":
            assert active > 0
            assert "stützt sie" in text[asset] or "würde sie belasten" in text[asset]
        if light[asset] == "rot":
            assert active < 0
            assert "belastet sie" in text[asset] or "würde sie stützen" in text[asset]
    assert "grün" in set(light) and "rot" in set(light)


@pytest.fixture(scope="module")
def recommendation(config: AppConfig):  # type: ignore[no-untyped-def]
    returns = _returns(config)
    probs = {"a": _probs(returns.index, 1), "b": _probs(returns.index, 2)}
    regimes = probs["a"].idxmax(axis=1).str.removeprefix("p_")
    conviction = pd.Series(0.6, index=returns.index)
    base = base_allocation(returns, config)
    overlay = apply_overlay(base.weights, config, {"US": "Spätphase (Finanzierungsstress)"}, {})
    when = returns.index[-1]
    rec = run_recommendation(
        config, returns, returns * 0.0, probs, conviction, regimes, when, overlay, simulations=40
    )
    return rec, returns, probs, regimes, conviction, overlay


def test_all_restrictions_hold(recommendation) -> None:  # type: ignore[no-untyped-def]
    rec = recommendation[0]
    assert set(rec.variants) == {
        *("a", "b", "ab", "basis"),
        *("a+overlay", "b+overlay", "ab+overlay"),
    }
    for variant in rec.variants.values():
        assert all(variant.target.checks.values()), variant.target.checks
        assert variant.target.tracking_error <= 0.03 + 1e-4


def test_decomposition_sums_exactly(recommendation) -> None:  # type: ignore[no-untyped-def]
    """Basis + Overlay + Beiträge der vier Umfelder = Ziel, ohne Rest."""
    rec = recommendation[0]
    for variant in rec.variants.values():
        parts = variant.target.parts
        total = parts["Basis"] + parts["Overlay"] + parts[list(QUADRANTS)].sum(axis=1)
        pd.testing.assert_series_equal(total, parts["Ziel"], check_names=False, atol=1e-12)
        pd.testing.assert_series_equal(
            parts["Ziel"], variant.target.weights, check_names=False, atol=1e-12
        )
    assert rec.variants["a"].target.parts["Overlay"].abs().max() == pytest.approx(0.0, abs=1e-12)
    assert rec.variants["a+overlay"].target.parts["Overlay"].abs().max() > 0


def test_main_variant_is_a_scaled_by_conviction_without_overlay(  # type: ignore[no-untyped-def]
    config: AppConfig, recommendation
) -> None:
    rec = recommendation[0]
    assert rec.main == "ab"
    main = rec.variants["ab"]
    pd.testing.assert_series_equal(main.probs, rec.variants["a"].probs, check_names=False)
    assert main.conviction == pytest.approx(0.6)
    assert main.target.parts["Overlay"].abs().max() == pytest.approx(0.0, abs=1e-12)


def test_no_lookahead_in_recommendation(  # type: ignore[no-untyped-def]
    config: AppConfig, recommendation
) -> None:
    """Renditen, Wahrscheinlichkeiten und Überzeugung nach t verändert: Empfehlung zu t gleich."""
    _, returns, probs, regimes, conviction, overlay = recommendation
    when = returns.index[100]
    later = returns.index > when

    def run(r: pd.DataFrame, p: dict[str, pd.DataFrame], c: pd.Series, g: pd.Series):  # type: ignore[no-untyped-def]
        return run_recommendation(config, r, r * 0.0, p, c, g, when, overlay, simulations=20)

    original = run(returns, probs, conviction, regimes)
    rng = np.random.default_rng(9)
    changed = returns.copy()
    changed.loc[later] = rng.normal(0.0, 0.1, size=changed.loc[later].shape)
    probs2 = {k: v.copy() for k, v in probs.items()}
    for frame in probs2.values():
        frame.loc[later] = rng.dirichlet(np.ones(4), size=int(later.sum()))
    conv2 = conviction.copy()
    conv2[later] = 0.01
    regimes2 = regimes.copy()
    regimes2[later] = "stagflation"
    perturbed = run(changed, probs2, conv2, regimes2)
    for key, variant in original.variants.items():
        pd.testing.assert_series_equal(
            variant.target.weights, perturbed.variants[key].target.weights
        )
        pd.testing.assert_series_equal(variant.lights, perturbed.variants[key].lights)
        pd.testing.assert_series_equal(variant.reasons, perturbed.variants[key].reasons)
    pd.testing.assert_frame_equal(original.base.cov, perturbed.base.cov)


def test_every_light_has_a_matching_reason(recommendation) -> None:  # type: ignore[no-untyped-def]
    rec = recommendation[0]
    for variant in rec.variants.values():
        assert set(variant.reasons.index) == set(variant.lights.index)
        shown = (variant.target.active * 100).round(1)
        for asset, light in variant.lights.items():
            expected = "grün" if shown[asset] >= 1 else "rot" if shown[asset] <= -1 else "gelb"
            assert light == expected
    texts = rec.variants["ab+overlay"].reasons
    assert "entwerten" in texts["gold"], "Overlay braucht eine makroökonomische Begründung"
    assert not any("λ" in t for t in texts)
