"""Makro-Einfluss (E-109): Stufen, Bausteine, Look-ahead."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from navigator.allocation.chain import expectation_matrix, tilt_limits
from navigator.allocation.influence import (
    direction_agreement,
    level_probabilities,
    levels,
    split_level,
    standardized_scores,
)
from navigator.backtest.engine import Decider, Inputs
from navigator.config import QUADRANTS, AppConfig
from navigator.paths import ProjectPaths
from navigator.regimes.compare import conviction


@pytest.fixture()
def scores() -> pd.DataFrame:
    rng = np.random.default_rng(3)
    index = pd.date_range("1980-01-31", periods=400, freq="ME")
    return pd.DataFrame(
        rng.normal(size=(400, 2)) * [0.3, 0.5], index=index, columns=["growth", "inflation"]
    )


def test_standardized_scores_have_unit_size_and_keep_the_sign(scores: pd.DataFrame) -> None:
    out = standardized_scores(scores)
    assert out.iloc[60:].std().between(0.85, 1.15).all()
    assert (np.sign(out) == np.sign(scores)).all().all()
    pd.testing.assert_frame_equal(out.iloc[:59], scores.iloc[:59])


def test_standardized_scores_have_no_lookahead(scores: pd.DataFrame) -> None:
    stamp = scores.index[250]
    changed = scores.copy()
    changed.loc[changed.index > stamp] *= 7
    pd.testing.assert_frame_equal(
        standardized_scores(scores).loc[:stamp], standardized_scores(changed).loc[:stamp]
    )
    k = 1.5
    pd.testing.assert_frame_equal(
        level_probabilities(scores, k, True).loc[:stamp],
        level_probabilities(changed, k, True).loc[:stamp],
    )


def test_direction_agreement(config: AppConfig) -> None:
    assets = list(config.regime_map.expectations)
    e, limits = expectation_matrix(config, assets), tilt_limits(config, assets)

    def vec(**p: float) -> np.ndarray:
        rest = (1 - sum(p.values())) / (4 - len(p))
        return np.array([p.get(q, rest) for q in QUADRANTS])

    boom, sure = vec(disinflationary_boom=0.4), vec(disinflationary_boom=1.0)
    assert direction_agreement(e, limits, boom, boom) == pytest.approx(1.0)
    # Unsicherheit zählt nicht doppelt: gleiche Richtung, verschiedene Sicherheit
    assert direction_agreement(e, limits, boom, sure) == pytest.approx(1.0)
    # Ohne Sicht einer Methode: halbe Stärke
    assert direction_agreement(e, limits, boom, np.full(4, 0.25)) == pytest.approx(0.5)
    near = direction_agreement(e, limits, sure, vec(reflation=1.0))
    far = direction_agreement(e, limits, sure, vec(deflationary_bust=1.0))
    stag = direction_agreement(e, limits, sure, vec(stagflation=1.0))
    assert near > max(far, stag), "Aufschwung und Überhitzung ähneln sich mehr als Rezession"
    assert 0 <= min(far, stag) < 0.35


def test_levels_and_names(config: AppConfig) -> None:
    known = levels(config)
    assert list(known) == ["zurueckhaltend", "ausgewogen", "stark"]
    first = known["zurueckhaltend"]
    assert (first.standardize, first.agreement, first.scale) == (False, "probabilities", 1.0)
    assert split_level("ab@stark") == ("ab", "stark") and split_level("ab") == ("ab", None)


def _level_inputs(config: AppConfig, scores: pd.DataFrame) -> Inputs:
    rng = np.random.default_rng(5)
    assets = [a for a in config.universe.enabled_assets() if a != "cash"]
    vols = rng.uniform(0.01, 0.05, size=len(assets))
    data = rng.normal(0.004, 1.0, size=(len(scores), len(assets))) * vols
    returns = pd.DataFrame(data, index=scores.index, columns=assets).assign(cash=0.001)
    a = level_probabilities(scores, config.regime_map.rules.logistic_k, False)
    b = pd.DataFrame(
        rng.dirichlet(np.full(4, 0.3), len(scores)), index=scores.index, columns=a.columns
    )
    plain = [x.rename(columns=lambda c: c.removeprefix("p_")) for x in (a, b)]
    agreed = conviction(*plain)
    regimes = a.idxmax(axis=1).str.removeprefix("p_")
    return Inputs(returns, {"a": a, "b": b}, agreed, regimes, scores=scores)


def test_levels_in_the_backtest(config: AppConfig, scores: pd.DataFrame) -> None:
    """Erste Stufe = Hauptstrategie; jede Stufe bewegt mehr; Grenzen gelten; kein Look-ahead."""
    data = _level_inputs(config, scores)
    decider = Decider(config, data)
    when = scores.index[300]
    known = levels(config)
    moved = {}
    for key, level in known.items():
        weights = decider.level_strategy(level)(when)
        base = decider.static_base(when)
        active = (weights - base).to_numpy()
        assert weights.sum() == pytest.approx(1.0) and (weights >= -1e-12).all()
        assert np.sqrt(active @ decider.frame(when).cov @ active) <= 0.03 + 1e-9
        moved[key] = np.abs(active).sum()
    main = decider.regime("ab", False)(when)
    pd.testing.assert_series_equal(decider.level_strategy(known["zurueckhaltend"])(when), main)
    assert moved["zurueckhaltend"] < moved["ausgewogen"] < moved["stark"]
    changed = scores.copy()
    changed.loc[changed.index > when] = -3.0
    later = Decider(config, replace(data, scores=changed))
    for level in known.values():
        pd.testing.assert_series_equal(
            decider.level_strategy(level)(when), later.level_strategy(level)(when)
        )


def test_level_inputs_have_no_lookahead(config: AppConfig, scores: pd.DataFrame) -> None:
    """Empfehlung je Stufe: Werte nach dem Stichtag ändern nichts."""
    from navigator.allocation.recommend import level_inputs

    data = _level_inputs(config, scores)
    assets = [a for a in config.regime_map.expectations if a != "cash"]
    when = scores.index[250]
    changed = scores.copy()
    changed.loc[changed.index > when] = 9.0
    b, b_changed = data.probs["b"], data.probs["b"].copy()
    b_changed.loc[b_changed.index > when] = 0.25
    for level in levels(config).values():
        first = level_inputs(config, level, scores, b, assets, when)
        second = level_inputs(config, level, changed, b_changed, assets, when)
        assert first is not None and second is not None
        pd.testing.assert_series_equal(first[0], second[0])
        assert first[1] == second[1] and 0 <= first[1] <= 1


def test_settings_choose_the_main_variant(config: AppConfig, tmp_path: Path) -> None:
    from navigator.settings import apply_settings, read_level, save_level, settings_file

    paths = ProjectPaths(tmp_path)
    assert apply_settings(config, paths) is config, "ohne Datei gilt die Konfiguration"
    save_level(config, paths, "stark")
    chosen = apply_settings(config, paths)
    assert chosen.base.outputs["main_variant"] == "ab@stark"
    assert config.base.outputs["main_variant"] == "ab", "Konfiguration bleibt unberührt"
    assert chosen.config_hash == config.config_hash
    save_level(config, paths, "zurueckhaltend")
    assert apply_settings(config, paths).base.outputs["main_variant"] == "ab"
    with pytest.raises(ValueError, match="unbekannte Stufe"):
        save_level(config, paths, "extrem")
    for broken in (
        "{kaputt",
        '{"makro_einfluss": "extrem"}',
        '{"makro_einfluss": ["stark"]}',
        "[]",
    ):
        settings_file(paths).write_text(broken, encoding="utf-8")
        assert read_level(config, paths) is None
