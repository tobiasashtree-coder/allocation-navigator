"""Befunde der elften Prüfung (E-171 bis E-174)."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from navigator.allocation.base import covariance, profile_base
from navigator.allocation.chain import build_target, expectation_matrix, tilt_limits
from navigator.allocation.influence import (
    agreed_strength,
    combined_strength,
    direction_agreement,
)
from navigator.allocation.portfolio import Portfolio, quota_breaches, trade_plan
from navigator.config import QUADRANTS, AppConfig, load_config
from navigator.paths import ProjectPaths
from navigator.settings import EQUITY_SPLITS, settings_file, with_choice

APP = Path(__file__).parents[1] / "src" / "navigator" / "dashboard" / "app.py"
CONFIG = Path(__file__).parents[1] / "config"
ASOF = pd.Timestamp("2026-11-30")
STARTS = {
    "60/40": {"equity_us": 0.6, "bond_eur_long": 0.4},
    "Aktien": {"equity_us": 0.7, "equity_europe": 0.3},
    "Anleihen": {"bond_eur_short": 1.0},
    "Geld": {"cash": 1.0},
    "gemischt": {"equity_em": 0.3, "gold": 0.3, "bond_high_yield": 0.2, "bitcoin": 0.2},
}
QUOTAS: list[dict[str, tuple[float, float]]] = [
    {},
    {"Anleihen": (0.5, 1.0)},
    {"Aktien": (0.3, 0.3)},
    {"Aktien": (0.0, 0.3), "Anleihen": (0.5, 0.7)},
    {"Liquidität": (0.1, 0.2), "Sachwerte": (0.0, 0.1)},
]


@pytest.fixture
def own() -> AppConfig:
    """Eigene Konfiguration: Diese Tests ändern sie."""
    return load_config(CONFIG)


@pytest.fixture
def returns(own: AppConfig) -> pd.DataFrame:
    """Zufällige Renditen mit realistisch verschiedenen Schwankungen."""
    rng = np.random.default_rng(11)
    names = list(own.universe.enabled_assets())
    size = np.array(
        [
            0.0003
            if n == "cash"
            else 0.004
            if n == "bond_eur_short"
            else 0.18
            if n == "bitcoin"
            else 0.015
            if n.startswith("bond")
            else 0.045
            for n in names
        ]
    )
    days = pd.date_range(end=ASOF, periods=90, freq="ME")
    return pd.DataFrame(rng.normal(0.003, 1, (90, len(names))) * size, days, names)


@pytest.mark.parametrize("split", list(EQUITY_SPLITS))
@pytest.mark.parametrize("profile", ["defensiv", "ausgeglichen", "wachstum", "offensiv"])
def test_every_plan_reaches_the_target(
    own: AppConfig, returns: pd.DataFrame, profile: str, split: str
) -> None:
    """Quartal für Quartal: Jedes erfüllbare Ziel ist nach höchstens zwölf Schritten erreicht."""
    band = 0.02
    for quotas in QUOTAS:
        config = with_choice(own, profile, [], split, None, quotas)
        target = profile_base(returns, config).weights
        for name, start in STARTS.items():
            held = Portfolio(pd.Series(start, dtype=float), 100_000.0)
            when, plan = ASOF, None
            for _ in range(12):
                when = when + pd.offsets.QuarterEnd(1)
                plan = trade_plan(held, target, config, when)
                assert "erledigt" not in plan.message, (quotas, name, plan.message)
                if not plan.needed:
                    break
                after = plan.table["Neu"].astype(float)
                if "equity_world" in after.index:
                    mix = pd.Series(config.base.equity_mix)
                    after = after.drop("equity_world").add(
                        after["equity_world"] * mix / mix.sum(), fill_value=0.0
                    )
                held = Portfolio(after, 100_000.0)
            assert plan is not None
            gap = float((plan.table["Neu"] - plan.table["Ziel"]).abs().max())
            assert gap < band + 1e-9, (profile, split, quotas, name, gap, plan.message)


def test_contradiction_falls_back_to_the_cautious_value(own: AppConfig) -> None:
    """Zeigen die Methoden gegeneinander, bremst jede Stufe wie „Zurückhaltend“ (E-173)."""
    names = [a for a in own.universe.enabled_assets() if a != "cash"]
    e, limits = expectation_matrix(own, names), tilt_limits(own, names)
    rng = np.random.default_rng(2)
    seen = 0
    for _ in range(2000):
        a, b = rng.dirichlet(np.ones(4), 2)
        cosine = 2 * direction_agreement(e, limits, a, b) - 1
        value, cautious = combined_strength(e, limits, a, b), agreed_strength(a, b)
        assert value >= cautious - 1e-12, "eine höhere Stufe bremst nie stärker"
        if cosine <= -0.3:
            seen += 1
            assert value == pytest.approx(cautious)
        if cosine >= 0:
            overlap = 1 - 0.5 * np.abs(a - b).sum()
            assert value == pytest.approx(max((1 + cosine) / 2, overlap))
    assert seen > 100
    assert len(QUADRANTS) == 4


def test_correlation_shrinkage_keeps_the_variances(own: AppConfig, returns: pd.DataFrame) -> None:
    risky = returns.drop(columns="cash")
    own.base.covariance["shrinkage"] = "ledoit_wolf_correlation"
    cov, _ = covariance(risky, own)
    age = np.arange(60)[::-1]
    w = 0.5 ** (age / 30.0)
    w /= w.sum()
    recent = risky.iloc[-60:]
    var = (w[:, None] * (recent - w @ recent.to_numpy()) ** 2).sum() * 12
    assert np.allclose(np.diag(cov), var)
    assert np.linalg.eigvalsh(cov.to_numpy()).min() > 0


@pytest.fixture
def project(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> ProjectPaths:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    return ProjectPaths(root, demo=True)


def test_first_start_asks_for_the_risk_profile(project: ProjectPaths) -> None:
    """Ohne bewusst gewähltes Profil gibt es keine Aufträge (E-172)."""
    project.portfolio.write_text("Klasse;Betrag\nAktien USA;70000\nGold;30000\n", "utf-8")
    settings_file(project).write_text('{"aktienregionen": "markt", "makro_einfluss": "ohne"}')
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception
    assert any("Triff zuerst" in x.value for x in at.info)
    assert at.radio(key="first_profile").value is None
    at.radio(key="first_profile").set_value("wachstum").run()
    at.radio(key="first_level").set_value("ohne").run()
    button = next(b for b in at.button if b.label == "So einrichten")
    assert not button.disabled
    button.click().run()
    assert '"profil": "wachstum"' in settings_file(project).read_text("utf-8")
    assert not any("Triff zuerst" in x.value for x in at.info)


def test_random_quotas_hold_after_the_orders(own: AppConfig, returns: pd.DataFrame) -> None:
    """E-175: Weggelassene Kleinaufträge dürfen keine Quote verletzen, die der Plan einhält."""
    rng = np.random.default_rng(5)
    names = list(own.universe.enabled_assets())
    groups = ["Aktien", "Anleihen", "Sachwerte", "Diversifikatoren"]
    checked = 0
    for _ in range(80):
        quotas: dict[str, tuple[float, float]] = {}
        for group in rng.choice(groups, rng.integers(1, 3), replace=False):
            low, high = sorted(rng.integers(0, 101, 2) / 100)
            quotas[str(group)] = (float(low), float(high))
        try:
            config = with_choice(own, "ausgeglichen", [], "einfach", None, quotas)
            base = profile_base(returns, config)
        except ValueError:
            continue  # Quoten widersprechen sich
        mix = pd.Series(config.base.equity_mix)
        held = pd.Series(rng.dirichlet(np.full(len(names), 0.3)), index=names)
        for quarter in range(12):
            regime = pd.Series(rng.dirichlet(np.full(4, 3.0)), index=list(QUADRANTS))
            target = build_target(base, config, regime, rng.random(), None, 2.0).weights
            when = ASOF + pd.offsets.QuarterEnd(quarter + 1)
            plan = trade_plan(Portfolio(held, 1e5), target, config, when)
            after = plan.table["Neu"].astype(float)
            if "equity_world" in after.index:
                world = after["equity_world"] * mix / mix.sum()
                after = after.drop("equity_world").add(world, fill_value=0.0)
            assert not quota_breaches(after, config), (quotas, plan.message)
            noise = pd.Series(1 + rng.normal(0, 0.04, len(after)), index=after.index)
            held = (after * noise).clip(lower=0.0)
            held /= held.sum()
            checked += 1
    assert checked > 300
