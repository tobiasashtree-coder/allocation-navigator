"""Regressionstests zu den Befunden der siebten Prüfung (E-152 bis E-157)."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from navigator.allocation.chain import agreement_words, opposed, situation_text
from navigator.allocation.influence import agreed_strength
from navigator.allocation.portfolio import (
    PortfolioError,
    parse_number,
    portfolio_from_values,
    read_portfolio,
    trade_plan,
)
from navigator.config import QUADRANTS, AppConfig
from navigator.dashboard.data import choose_profile, context_from_env, implementation_facts
from navigator.data.own import OwnFileError, aliases, read_own, save_upload
from navigator.desktop import free_port
from navigator.jobs import cli_command
from navigator.monthly import MonthlyRun
from navigator.paths import ProjectPaths, write_atomic
from navigator.regimes.compare import conviction, direction
from navigator.reporting.views import CHAIN_VERSION, View, macro_advice, tested_with
from navigator.settings import save_level, with_choice

ROOT = Path(__file__).parents[1]
APP = ROOT / "src" / "navigator" / "dashboard" / "app.py"
NOVEMBER = pd.Timestamp("2026-11-30")
tested_with.__test__ = False  # type: ignore[attr-defined]


@pytest.fixture
def project(
    cli_outputs: ProjectPaths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> ProjectPaths:
    root = tmp_path / "project"
    shutil.copytree(cli_outputs.root, root)
    monkeypatch.setenv("NAVIGATOR_ROOT", str(root))
    monkeypatch.setenv("NAVIGATOR_DEMO", "1")
    return ProjectPaths(root, demo=True)


def _frame(*values: float) -> pd.DataFrame:
    return pd.DataFrame([values], columns=list(QUADRANTS), index=[NOVEMBER], dtype=float)


# ------------------------------------------------------- Einigkeit (E-152)
def test_opposite_views_are_not_called_agreement() -> None:
    """Fall aus der Prüfung: A fast neutral, B in der Gegenrichtung."""
    a, b = _frame(0.21, 0.30, 0.20, 0.29), _frame(0.33, 0.13, 0.42, 0.12)
    assert direction(a, b).iloc[0] < 0.05
    assert conviction(a, b).iloc[0] < 0.05
    text = situation_text(a.iloc[0], b.iloc[0], float(conviction(a, b).iloc[0]))
    assert "entgegengesetzte Richtungen" in text and "weitgehend einig" not in text


def test_conviction_never_exceeds_similarity_and_is_one_for_equal_views() -> None:
    rng = np.random.default_rng(3)
    a = pd.DataFrame(rng.dirichlet(np.ones(4), 300), columns=list(QUADRANTS))
    b = pd.DataFrame(rng.dirichlet(np.ones(4), 300), columns=list(QUADRANTS))
    value = conviction(a, b)
    assert (value <= 1 - 0.5 * (a - b).abs().sum(axis=1) + 1e-12).all() and (value >= 0).all()
    assert conviction(a, a).to_numpy() == pytest.approx(1.0)
    gaps = a.copy()
    gaps.iloc[0] = np.nan
    assert np.isnan(conviction(gaps, b).iloc[0])


def test_first_level_equals_the_main_variant() -> None:
    """Eine Formel für Empfehlung, Stufenvergleich und Zufallstest."""
    rng = np.random.default_rng(8)
    a = pd.DataFrame(rng.dirichlet(np.ones(4), 200), columns=list(QUADRANTS))
    b = pd.DataFrame(rng.dirichlet(np.ones(4), 200), columns=list(QUADRANTS))
    single = [agreed_strength(x, y) for x, y in zip(a.to_numpy(), b.to_numpy(), strict=True)]
    assert single == pytest.approx(conviction(a, b).tolist())


def test_agreement_words_follow_direction() -> None:
    a, b = _frame(0.4, 0.3, 0.2, 0.1).iloc[0], _frame(0.1, 0.2, 0.3, 0.4).iloc[0]
    assert opposed(a, b) == pytest.approx(-1.0) and opposed(a, None) is None
    assert "entgegengesetzt" in agreement_words(-0.9, 0.6)
    assert agreement_words(0.9, 0.7) == "Die Methoden sind sich weitgehend einig"


# ------------------------------------------------------- Obergrenze, Eingaben (E-153)
def test_small_drift_above_the_cap_is_no_alarm(config: AppConfig) -> None:
    target = pd.Series({"bitcoin": 0.03, "equity_us": 0.97})
    calm = trade_plan(
        portfolio_from_values({"bitcoin": 3.05, "equity_us": 96.95}), target, config, NOVEMBER
    )
    assert not calm.needed and not calm.violations
    high = trade_plan(
        portfolio_from_values({"bitcoin": 6.0, "equity_us": 94.0}), target, config, NOVEMBER
    )
    assert high.violations and "Grenze des Programms" in high.violations[0]
    assert "deine Vorgaben" not in high.violations[0]
    banned = with_choice(config, "ausgeglichen", ["bitcoin"], "risiko")
    tiny = trade_plan(
        portfolio_from_values({"bitcoin": 0.4, "equity_us": 99.6}),
        pd.Series({"equity_us": 1.0}),
        banned,
        NOVEMBER,
    )
    assert tiny.table.loc["bitcoin", "Neu"] == pytest.approx(0.0), "Ausschluss kennt keine Toleranz"


@pytest.mark.parametrize("text", ["nan", "inf", "-inf"])
def test_not_a_number_is_rejected(text: str, config: AppConfig, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="keine Zahl"):
        parse_number(text)
    path = tmp_path / "portfolio.csv"
    path.write_text(f"Klasse;Betrag\nGold;{text}\nAktien USA;100\n", encoding="utf-8")
    with pytest.raises(PortfolioError, match="ist keine Zahl"):
        read_portfolio(path, config)


# ------------------------------------------------------- Kaputte Konfiguration über den Startweg
def test_server_starts_with_broken_config(project: ProjectPaths) -> None:
    """``serve`` muss auch mit kaputter Konfiguration laufen, sonst fehlt der Reparaturknopf."""
    (project.config / "base.yaml").write_text("method: [", encoding="utf-8")
    port = free_port()
    command = [*cli_command(), "serve", "--port", str(port), "--root", str(project.root), "--demo"]
    process = subprocess.Popen(
        command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(os.environ)
    )
    try:
        for _ in range(120):
            assert process.poll() is None, "Server beendet sich"
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=2):
                    break
            except OSError:
                time.sleep(0.5)
        else:
            pytest.fail("Server antwortet nicht")
    finally:
        process.terminate()
        process.wait(timeout=20)


# ------------------------------------------------------- Texte zur Auswahl (E-156)
def test_captions_follow_the_selection(project: ProjectPaths) -> None:
    ctx = context_from_env()
    calm = implementation_facts(ctx)["risiko"]
    bold = implementation_facts(ctx, "offensiv", [])["risiko"]
    assert bold.volatility > calm.volatility and not bold.em_over_us
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    at.sidebar.radio[0].set_value("Mein Profil").run()
    before = at.radio(key="split_choice").proto.captions[0]
    at.radio(key="profile_choice").set_value("offensiv").run()
    after = at.radio(key="split_choice").proto.captions[0]
    assert not at.exception and before != after
    assert "Schwellenländer wiegen hier mehr" not in after


def test_bitcoin_hint_uses_the_shown_backtest(config: AppConfig) -> None:
    names = ["Basis (statisch)", "Basis ohne Bitcoin"]
    table = pd.DataFrame({"Rendite p. a.": [0.08, 0.07]}, index=names)
    view = View(
        "backtest", {"metrics_test": table}, {"chain_version": CHAIN_VERSION, "exclude": []}
    )
    assert view.current
    text = tested_with(view, with_choice(config, "ausgeglichen", ["bitcoin"], "risiko"))
    assert "7,0 %" in text and "8,0 %" in text and "5,1" not in text
    fallback = tested_with(None, with_choice(config, "ausgeglichen", ["bitcoin"], "risiko"))
    assert "Referenzlauf" in fallback


def test_advice_follows_the_evidence() -> None:
    assert "„Ohne“" in macro_advice(None)
    names = ["Basis (statisch)", "A mit Bestätigung durch B"]
    table = pd.DataFrame({"Rendite p. a.": [0.05, 0.07]}, index=names)
    view = View(
        "backtest", {"metrics_test": table}, {"chain_version": CHAIN_VERSION, "placebo_p": 0.01}
    )
    assert macro_advice(view) == ""


def test_debt_toggle_explains_the_level(project: ProjectPaths) -> None:
    save_level(context_from_env().config, project, "stark")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    at.sidebar.toggle[0].set_value(True).run()
    assert not at.exception and any("deine Stufe pausiert" in c.value for c in at.sidebar.caption)


# ------------------------------------------------------- Zustände (E-155)
def test_steps_separate_hints_from_warnings() -> None:
    run = MonthlyRun()
    assert run.run("Validierung", lambda: "Hinweis: 0 Fehler, 41 Warnungen")
    assert run.run("Empfehlung", lambda: "Warnung: Prüfungen verletzt")
    assert [s.status for s in run.steps] == ["Hinweis", "Warnung"] and run.ok
    assert run.steps[0].message == "0 Fehler, 41 Warnungen"


# ------------------------------------------------------- Importformate (E-157)
def test_one_row_per_price_with_isin(config: AppConfig, tmp_path: Path) -> None:
    gold = config.universe.assets["gold"].example
    assert gold is not None
    text = (
        "Datum;ISIN;Name;Kurs;Währung\n"
        f"31.10.2026;{gold.isin};Gold;100,5;EUR\n30.11.2026;{gold.isin};Gold;101,5;EUR\n"
        "30.11.2026;XX0000000000;Fremd;1;EUR\n"
    )
    names, notes = save_upload(config, tmp_path, "export.csv", text.encode())
    assert names == ["gold"] and "XX0000000000" in notes[0]
    found = read_own(tmp_path, "gold", aliases(config))
    assert found is not None and found[1] == "EUR" and list(found[0]) == [100.5, 101.5]


def test_excel_with_names_and_isin(config: AppConfig, tmp_path: Path) -> None:
    example = config.universe.assets["bond_em"].example
    assert example is not None
    frame = pd.DataFrame(
        {
            "Datum": pd.to_datetime(["2026-10-31", "2026-11-30"]),
            "Aktien USA EUR": [1250.0, 1251.5],
            f"{example.isin} USD": [10.0, None],
            "gold USD": [2000, 2100],
        }
    )
    buffer = io.BytesIO()
    frame.to_excel(buffer, index=False)
    with pytest.raises(OwnFileError, match="zu wenige Werte"):  # bond_em hat nur einen Kurs
        save_upload(config, tmp_path, "export.xlsx", buffer.getvalue())
    assert read_own(tmp_path, "gold", aliases(config)) is None, "nichts halb übernommen"
    frame.loc[1, f"{example.isin} USD"] = 11.0
    buffer = io.BytesIO()
    frame.to_excel(buffer, index=False)
    names, _ = save_upload(config, tmp_path, "export.xlsx", buffer.getvalue())
    assert set(names) == {"equity_us", "bond_em", "gold"}
    found = read_own(tmp_path, "equity_us", aliases(config))
    assert found is not None and list(found[0]) == [1250.0, 1251.5]


def test_unusable_upload_is_explained(config: AppConfig, tmp_path: Path) -> None:
    with pytest.raises(OwnFileError, match="keine bekannte Klasse"):
        save_upload(config, tmp_path, "x.csv", b"Datum;foo EUR\n31.10.2026;1\n30.11.2026;2\n")
    with pytest.raises(OwnFileError, match="nicht lesbar"):
        save_upload(config, tmp_path, "x.xlsx", b"kein Excel")


def test_profile_change_keeps_captions_valid(project: ProjectPaths) -> None:
    choose_profile(context_from_env(), "offensiv", ["gold"], "kompakt")
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    at.sidebar.radio[0].set_value("Mein Profil").run()
    assert not at.exception
    assert "Gold" not in " ".join(at.radio(key="split_choice").proto.captions)


def test_replacing_a_file_waits_for_readers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows sperrt eine Datei, solange sie gelesen wird: warten statt Meldung verlieren."""
    real, tries = Path.replace, []

    def busy(self: Path, target: Path) -> Path:
        tries.append(1)
        if len(tries) < 4:
            raise PermissionError("gesperrt")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", busy)
    write_atomic(tmp_path / "progress.json", "fertig")
    assert len(tries) == 4
    assert (tmp_path / "progress.json").read_text("utf-8") == "fertig"
