"""Befunde der dritten Prüfung (E-131 bis E-134)."""

from __future__ import annotations

import itertools
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from navigator.allocation.influence import combined_strength
from navigator.allocation.recommend import (
    RecommendInputs,
    current_returns,
    gather_inputs,
    inputs_folder,
    recommend_from,
    write_report,
)
from navigator.config import QUADRANTS, AppConfig
from navigator.dashboard.data import Context, choose_profile
from navigator.data.own import OwnFileError, read_own
from navigator.data.pipeline import make_cache, make_providers, update_data
from navigator.data.universe import SeriesLoader, UniverseBuilder
from navigator.monthly import write_monthly_report
from navigator.paths import ProjectPaths
from navigator.regimes.hmm import evidence_weight
from navigator.reporting.views import View, recommendation_view, shown_phases, snapshot_path
from navigator.settings import EQUITY_SPLITS, level_labels, level_variant, with_choice

END = pd.Timestamp("2026-09-30")


@pytest.fixture(scope="module")
def inputs(config: AppConfig, demo_project: ProjectPaths) -> RecommendInputs:
    return gather_inputs(config, demo_project, END)


@pytest.fixture()
def paths(tmp_path: Path) -> ProjectPaths:
    shutil.copytree(Path(__file__).parents[1] / "config", tmp_path / "config")
    out = ProjectPaths(tmp_path, demo=True)
    out.ensure()
    return out


PROFILES = ("defensiv", "ausgeglichen", "wachstum", "offensiv")
CASES = list(itertools.product(PROFILES, EQUITY_SPLITS, ([], ["bitcoin"])))


@pytest.mark.parametrize(("profile", "split", "exclude"), CASES)
def test_every_profile_reaches_the_finished_report(
    config: AppConfig,
    inputs: RecommendInputs,
    paths: ProjectPaths,
    profile: str,
    split: str,
    exclude: list[str],
) -> None:
    """Jedes Profil, jede Umsetzung und jede Stufe bis zum fertigen Monatsbericht."""
    chosen = with_choice(config, profile, exclude, split)
    for level in level_labels(config):
        chosen.base.outputs["main_variant"] = level_variant(config, level)
        rec = recommend_from(inputs, chosen, END, simulations=2)
        write_report(chosen, paths, rec)
        view = recommendation_view(rec, chosen)
        view.save(snapshot_path(paths.reports, "recommend"))
        text = write_monthly_report(chosen, paths, None).read_text(encoding="utf-8")
        label = config.base.profiles[profile].label
        assert f"**Anlegerprofil:** {label}" in text and level_labels(config)[level] in text
        for variant in rec.variants.values():
            weights = variant.target.weights
            assert weights.sum() == pytest.approx(1.0) and all(variant.target.checks.values())
            assert "bitcoin" not in exclude or weights.get("bitcoin", 0.0) == 0.0
            if profile == "defensiv":
                assert weights["cash"] == pytest.approx(0.40)


def test_failed_change_keeps_the_old_profile(
    config: AppConfig, inputs: RecommendInputs, paths: ProjectPaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scheitert die Rechnung, bleiben Einstellung, Empfehlung und Bericht unverändert."""
    from navigator.allocation import recommend

    inputs.save(inputs_folder(paths))
    path = snapshot_path(paths.reports, "recommend")
    recommendation_view(recommend_from(inputs, config, END, simulations=0), config).save(path)
    before = path.read_text(encoding="utf-8")
    ctx = Context(config, paths)

    def fail(*args: object, **kwargs: object) -> None:
        raise ValueError("Kurse fehlen")

    monkeypatch.setattr(recommend, "recommend_from", fail)
    with pytest.raises(ValueError, match="Kurse fehlen"):
        choose_profile(ctx, "defensiv", ["bitcoin"])
    assert ctx.config.base.profile == "ausgeglichen"
    assert not (paths.root / "demo_einstellungen.json").exists()
    assert path.read_text(encoding="utf-8") == before


def test_report_shows_the_profile_of_its_numbers(
    config: AppConfig, inputs: RecommendInputs, paths: ProjectPaths
) -> None:
    """Der Bericht nennt das Profil der Zahlen, nicht das inzwischen eingestellte."""
    view = recommendation_view(recommend_from(inputs, config, END, simulations=0), config)
    view.save(snapshot_path(paths.reports, "recommend"))
    other = with_choice(config, "defensiv", [], "risiko")
    text = write_monthly_report(other, paths, None).read_text(encoding="utf-8")
    assert "**Anlegerprofil:** Ausgeglichen" in text
    assert "Eingestellt ist inzwischen das Profil Defensiv" in text


def _without_last(frame: pd.DataFrame, asset: str, months: int) -> pd.DataFrame:
    out = frame.copy()
    out.loc[out.index[out.index <= END][-months:], asset] = np.nan
    return out


def test_missing_month_never_drops_an_asset(config: AppConfig, inputs: RecommendInputs) -> None:
    """Fehlt Gold der jüngste Monat, bleibt Gold im Ziel, und der Hinweis nennt es."""
    from dataclasses import replace

    late = replace(inputs, returns=_without_last(inputs.returns, "gold", 1))
    rec = recommend_from(late, config, END, simulations=0)
    full = recommend_from(inputs, config, END, simulations=0)
    target = rec.variants["ab"].target
    assert target.weights["gold"] == pytest.approx(full.variants["ab"].target.weights["gold"], 0.2)
    assert any("Gold" in note for note in rec.notes)
    assert target.checks["Daten aktuell"] is False
    assert "Gold" in " ".join(recommendation_view(rec, config).values["notes"])


def test_old_prices_stop_the_recommendation(config: AppConfig, inputs: RecommendInputs) -> None:
    from dataclasses import replace

    old = replace(inputs, returns=_without_last(inputs.returns, "gold", 5))
    with pytest.raises(ValueError, match="Gold"):
        recommend_from(old, config, END, simulations=0)
    # Ohne Gold geht es weiter
    without = with_choice(config, "ausgeglichen", ["gold"], "risiko")
    assert "gold" not in recommend_from(old, without, END, simulations=0).base.cov.index
    stale = replace(inputs, a=inputs.a[inputs.a.index <= END - pd.DateOffset(months=8)])
    with pytest.raises(ValueError, match="Methode A"):
        recommend_from(stale, config, END, simulations=0)


def test_fresh_data_need_no_note(config: AppConfig, inputs: RecommendInputs) -> None:
    known, notes = current_returns(inputs.returns, config, END)
    assert notes == [] and known.index[-1] == END


def test_stronger_level_never_brakes_more() -> None:
    rng = np.random.default_rng(1)
    expectations, limits = rng.integers(-2, 3, (12, 4)).astype(float), np.full(12, 0.1)
    for _ in range(50):
        a, b = rng.dirichlet(np.ones(4)), rng.dirichlet(np.ones(4) * 0.2)
        overlap = 1 - 0.5 * np.abs(a - b).sum()
        assert combined_strength(expectations, limits, a, b) >= overlap - 1e-12


def test_correlated_features_count_less() -> None:
    """Zehnmal dieselbe Nachricht zählt etwa einmal, zehn unabhängige zählen voll (E-133)."""
    rng = np.random.default_rng(2)
    one = rng.normal(size=400)
    same = pd.DataFrame({f"f{i}": one + rng.normal(0, 0.05, 400) for i in range(10)})
    free = pd.DataFrame(rng.normal(size=(400, 10)))
    assert evidence_weight(same) == pytest.approx(0.1, abs=0.01)
    assert evidence_weight(free) > 0.9


def test_debt_phase_needs_enough_components(config: AppConfig) -> None:
    history = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-11-30"] * 2),
            "country": ["US", "CN"],
            "score": [55.0, 75.0],
            "components": [9, 4],
            "phase": ["Übertreibung", "Spätphase (Finanzierungsstress)"],
        }
    )
    out = shown_phases(history, config)["phase"]
    assert out["US"] == "Übertreibung" and out["CN"] == "zu wenige Messwerte"


def test_own_price_file_replaces_the_web_source(config: AppConfig, paths: ProjectPaths) -> None:
    """Eigene Kurse haben Vorrang und werden nicht aus dem Netz geholt (E-134)."""
    folder = paths.static / "eigene"
    folder.mkdir(parents=True)
    months = pd.date_range("2015-01-31", "2026-09-30", freq="ME")
    index = 100 * 1.01 ** np.arange(len(months))
    rows = [
        f"{d:%d.%m.%Y};{v:.4f}".replace(".", ",").replace(f"{d:%d,%m,%Y}", f"{d:%d.%m.%Y}")
        for d, v in zip(months, index, strict=True)
    ]
    (folder / "gold.csv").write_text("Datum;EUR\n" + "\n".join(rows), encoding="utf-8")
    results = update_data(config, paths, only="asset.gold", snapshot=False)
    assert next(r for r in results if r.key == "asset.gold.gld").provider == "eigene Datei"
    loader = SeriesLoader(make_cache(config, paths), make_providers(config, paths))
    gold = UniverseBuilder(config, loader).build("EUR").returns["gold"].dropna()
    assert gold.loc["2016":].to_numpy() == pytest.approx(0.01, abs=1e-6)
    (folder / "gold.csv").write_text("Datum;Kurs\n31.01.2020;1", encoding="utf-8")
    with pytest.raises(OwnFileError, match="Währung"):
        read_own(paths.static, "gold")


def test_views_store_the_profile(config: AppConfig, inputs: RecommendInputs) -> None:
    view = recommendation_view(recommend_from(inputs, config, END, simulations=0), config)
    assert isinstance(view, View) and view.values["profile_text"] == "Ausgeglichen"
    overlay = view.values["situations"]["ab+overlay"]
    assert "Schuldenzyklus verschiebt zusätzlich" in overlay
    assert list(QUADRANTS)
