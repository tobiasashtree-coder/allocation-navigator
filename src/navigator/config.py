"""Konfigurationsschemas (pydantic) und Laden der YAML-Dateien.

Alle Parameter des Tools stehen in ``config/*.yaml`` und werden hier validiert.
Der Konfigurations-Hash geht in jedes Laufprotokoll ein, damit jeder Lauf
reproduzierbar einem Konfigurationsstand zugeordnet werden kann.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

CONFIG_FILES = (
    "universe.yaml",
    "sources.yaml",
    "indicators.yaml",
    "currency.yaml",
    "regime_map.yaml",
    "base.yaml",
    "debt_cycle.yaml",
    "backtest.yaml",
)

Quality = Literal["original", "proxy", "synthetisch"]
SeriesKind = Literal["price", "level", "returns", "yield", "rate", "fx", "macro"]
SegmentKind = Literal[
    "price",
    "level",
    "returns",
    "synthetic_bond",
    "synthetic_linker",
    "blend",
    "excess_plus_cash",
    "cash",
]
QUADRANTS = ("disinflationary_boom", "reflation", "deflationary_bust", "stagflation")


def source_base(name: str) -> str:
    """Quellenname ohne Kandidaten-Endung: ``ecb#2`` → ``ecb``.

    Mit ``#n`` lassen sich je Reihe mehrere Schlüssel derselben Quelle angeben; der
    Kandidat mit der kleineren Nummer hat Vorrang.
    """
    return name.split("#", 1)[0]


class StrictModel(BaseModel):
    """Basis für alle Schemas: unbekannte Schlüssel sind Fehler (Tippfehler fallen auf)."""

    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- Quellen


class SourceConfig(StrictModel):
    """Eine Datenquelle hinter der gemeinsamen Provider-Schnittstelle."""

    enabled: bool = True
    priority: int = Field(default=100, description="Kleinere Zahl = höhere Priorität")
    paid: bool = False
    api_key_env: str | None = None
    requires_key: bool = False
    rate_limit_per_min: float | None = None
    license: str = ""
    license_url: str = ""
    commercial_use: bool = False
    private_only: bool = False  # ausdrücklich nur private oder nicht gewerbliche Nutzung
    note: str = ""
    options: dict[str, Any] = Field(default_factory=dict)


class CacheConfig(StrictModel):
    """Einstellungen des Rohdaten-Caches."""

    max_age_hours: float = 20.0
    price_overlap_days: int = 15
    static_max_age_days: int = 30


class SourcesConfig(StrictModel):
    """Inhalt von ``sources.yaml``."""

    cross_check_tolerance: float = 0.005
    cache: CacheConfig = Field(default_factory=CacheConfig)
    sources: dict[str, SourceConfig]

    def private_blocked(self) -> tuple[frozenset[str], frozenset[str]]:
        """Abgeschaltete Quellen und Datensätze, die nur privat genutzt werden dürfen (E-218)."""
        names = frozenset(n for n, s in self.sources.items() if s.private_only and not s.enabled)
        static = self.sources.get("static")
        options = {} if static is None else static.options
        private = set(options.get("private_only_datasets", []))
        return names, frozenset(private - set(options.get("datasets", {})))


# ------------------------------------------------------------------------- Universum


class BlendComponent(StrictModel):
    """Bestandteil einer gewichteten Mischung von Renditereihen."""

    symbols: dict[str, str]
    weight: float


class CostStep(StrictModel):
    """Laufender Kostenabschlag ab einem Monat (Prozent p. a. als Dezimalzahl)."""

    start: str
    annual: float = Field(ge=0.0, le=0.2)


class Segment(StrictModel):
    """Ein Abschnitt der Historie einer Assetklasse (Proxy oder Backfill)."""

    id: str
    kind: SegmentKind
    quality: Quality
    backfill: bool = False
    currency: str = "USD"
    expected_start: str | None = None
    symbols: dict[str, str] = Field(default_factory=dict)
    fallback_symbols: dict[str, str] = Field(default_factory=dict)
    distributing: bool = False
    yield_symbols: dict[str, str] = Field(default_factory=dict)
    maturity_years: float | None = None
    cpi_symbols: dict[str, str] = Field(default_factory=dict)
    components: list[BlendComponent] = Field(default_factory=list)
    cost_schedule: list[CostStep] = Field(default_factory=list)
    verified: bool = False
    note: str = ""
    known_gap: str = ""  # bekannter Grund, warum die Reihe anders läuft als ihr Vorgänger

    @model_validator(mode="after")
    def _check_kind(self) -> Segment:
        if self.kind in ("price", "level", "returns", "excess_plus_cash") and not self.symbols:
            raise ValueError(f"Segment {self.id}: 'symbols' fehlt für kind={self.kind}")
        synthetic = self.kind in ("synthetic_bond", "synthetic_linker")
        if synthetic and (not self.yield_symbols or self.maturity_years is None):
            raise ValueError(f"Segment {self.id}: 'yield_symbols' und 'maturity_years' nötig")
        if self.kind == "synthetic_linker" and not self.cpi_symbols:
            raise ValueError(f"Segment {self.id}: 'cpi_symbols' fehlt")
        if self.kind == "blend":
            total = sum(c.weight for c in self.components)
            if not self.components or abs(total - 1.0) > 1e-9:
                raise ValueError(f"Segment {self.id}: Gewichte der Mischung müssen 1 ergeben")
        return self


class FundExample(StrictModel):
    """Beispiel für die Umsetzung einer Klasse; keine Empfehlung (E-118)."""

    name: str
    isin: str = Field(pattern=r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
    ter: float | None = None  # laufende Kosten in Prozent pro Jahr
    note: str = ""


class AssetClass(StrictModel):
    """Eine Assetklasse des Anlageuniversums."""

    name: str
    group: Literal["Aktien", "Anleihen", "Sachwerte", "Diversifikatoren", "Liquidität"]
    role: str
    optional: bool = False
    enabled: bool = True
    hedged: bool = False
    max_weight: float | None = None
    in_regime_features: bool = True
    fx_exposure: dict[str, float] = Field(default_factory=dict)
    hedge_common: bool = False  # währungsgesicherte Anteilsklassen sind verbreitet (E-204)
    segments: list[Segment]
    example: FundExample | None = None

    @model_validator(mode="after")
    def _check(self) -> AssetClass:
        if not self.segments:
            raise ValueError(f"{self.name}: mindestens ein Segment nötig")
        if self.fx_exposure and abs(sum(self.fx_exposure.values()) - 1.0) > 1e-6:
            raise ValueError(f"{self.name}: fx_exposure muss sich zu 1 summieren")
        return self


class ReferenceSeries(StrictModel):
    """Vergleichsreihe außerhalb des Universums (z. B. NAV-Näherung privater Infrastruktur)."""

    name: str
    kind: SeriesKind = "price"
    currency: str = "USD"
    symbols: dict[str, str]
    purpose: str = ""


class CalibrationConfig(StrictModel):
    """Gleitende Kalibrierung an der Naht zwischen Backfill und Proxy."""

    window_months: int = 36
    min_months: int = 12
    shrinkage: float = 0.5
    min_correlation: float = 0.6
    beta_bounds: tuple[float, float] = (0.5, 2.0)
    alpha_bound_monthly: float = 0.0


class UniverseConfig(StrictModel):
    """Inhalt von ``universe.yaml``."""

    calibration: CalibrationConfig = Field(default_factory=CalibrationConfig)
    assets: dict[str, AssetClass]
    references: dict[str, ReferenceSeries] = Field(default_factory=dict)

    def enabled_assets(self) -> dict[str, AssetClass]:
        """Alle eingeschalteten Assetklassen."""
        return {k: a for k, a in self.assets.items() if a.enabled}


# --------------------------------------------------------------------------- Währung


class FxSeries(StrictModel):
    """Eine Wechselkursreihe mit ihrer Notierungsform."""

    currency: str
    quote: Literal["per_eur", "usd_per_unit", "per_usd", "dem_per_usd"]
    symbols: dict[str, str]
    note: str = ""


class RateSegment(StrictModel):
    """Abschnitt einer Kurzfristzins-Historie (Prozent p. a.)."""

    id: str
    symbols: dict[str, str]
    note: str = ""


class CurrencyConfig(StrictModel):
    """Inhalt von ``currency.yaml``."""

    base: str = "EUR"
    supported: list[str] = Field(default_factory=lambda: ["EUR", "USD", "CHF", "GBP"])
    dem_per_eur: float = 1.95583
    fx_series: list[FxSeries]
    short_rates: dict[str, list[RateSegment]]
    scenario_shock: float = 0.10

    @model_validator(mode="after")
    def _check(self) -> CurrencyConfig:
        if self.base not in self.supported:
            raise ValueError("Basiswährung muss in 'supported' enthalten sein")
        missing = [c for c in self.supported if c not in self.short_rates]
        if missing:
            raise ValueError(f"Kurzfristzinsen fehlen für: {missing}")
        return self


# ------------------------------------------------------------------------ Indikatoren


class PublicationLag(StrictModel):
    """Konservative Veröffentlichungsverzögerung nach Periodenende."""

    months: int = 0
    days: int = 0


class Indicator(StrictModel):
    """Ein Makro- oder Marktindikator."""

    name: str
    region: str
    axis: Literal["growth", "inflation", "credit_cycle", "debt_cycle", "market"]
    symbols: dict[str, str] = Field(default_factory=dict)
    derived_from: list[str] = Field(default_factory=list)
    frequency: Literal["D", "M", "Q", "A"] = "M"
    vintages: bool = False
    publication_lag: PublicationLag = Field(default_factory=PublicationLag)
    change: Literal["pct", "diff", "level", "core_momentum", "yoy_momentum"] = "pct"
    invert: bool = False
    optional: bool = False  # Ausfall stoppt den Monatslauf nicht (geht in kein Regime ein)
    verified: bool = False
    note: str = ""

    @model_validator(mode="after")
    def _check(self) -> Indicator:
        if bool(self.symbols) == bool(self.derived_from):
            raise ValueError(f"{self.name}: entweder 'symbols' oder 'derived_from' angeben")
        if self.derived_from and len(self.derived_from) != 2:
            raise ValueError(f"{self.name}: 'derived_from' braucht genau zwei Indikatoren (a − b)")
        return self


class IndicatorDefaults(StrictModel):
    """Gemeinsame Transformation (Abschnitt 4.1 der Spezifikation)."""

    change_months: int = 6
    zscore_window_months: int = 120
    zscore_min_months: int = 60
    clip: float = 3.0


class IndicatorsConfig(StrictModel):
    """Inhalt von ``indicators.yaml``."""

    defaults: IndicatorDefaults = Field(default_factory=IndicatorDefaults)
    region_weights: dict[str, float] = Field(default_factory=dict)
    indicators: dict[str, Indicator]


# -------------------------------------------------- spätere Meilensteine (festgeschrieben)


class RegimeRules(StrictModel):
    """Parameter der regelbasierten Regime-Erkennung (Abschnitt 4.2)."""

    logistic_k: float = 1.5
    neutral_band: float = 0.25
    confirm_months: int = 2
    switch_probability: float = 0.60


class CreditCycleRules(StrictModel):
    """Schwellen des kurzfristigen Schuldenzyklus (Abschnitt 4.3), alle in Prozentpunkten."""

    contraction_spread_widening: float = 0.50
    contraction_policy_cut: float = 0.25
    late_real_gap_min: float = 0.0
    late_curve_max: float = 0.50
    early_policy_cut_12m: float = 0.50
    early_real_gap_max: float = -1.0
    early_curve_min: float = 1.50
    credit_trend_years: int = 5
    confirm_months: int = 2
    neutral_rstar_fallback: str = "rolling_real_rate_10y"


class HmmConfig(StrictModel):
    """Parameter der Methode B (Abschnitt 5.1)."""

    n_states: int = 4
    bic_states: list[int] = Field(default_factory=lambda: [3, 4, 5, 6])
    covariance: Literal["diag"] = "diag"
    n_starts: int = 5
    max_iter: int = 300
    tol: float = 1e-4
    seed: int = 20261117
    min_train_months: int = 120
    refit_month: int = 12
    start: str = "1965-01"
    indicator_features: list[str] = Field(default_factory=list)
    market_features: list[str] = Field(default_factory=list)
    min_feature_share: float = 0.5
    stress_threshold: float = 0.75


class Episode(StrictModel):
    """Bekannte Episode für den Plausibilitätscheck (Abnahme M2)."""

    name: str
    start: str
    end: str
    expected: list[str]
    note: str = ""


class RegimeMapConfig(StrictModel):
    """Inhalt von ``regime_map.yaml``: Erwartungsvektoren je Klasse und Quadrant."""

    status: str = "Entwurf"
    scale_note: str = ""
    rules: RegimeRules = Field(default_factory=RegimeRules)
    credit_cycle: CreditCycleRules = Field(default_factory=CreditCycleRules)
    hmm: HmmConfig = Field(default_factory=HmmConfig)
    episodes: list[Episode] = Field(default_factory=list)
    quadrants: dict[str, str]
    expectations: dict[str, dict[str, float]]

    @model_validator(mode="after")
    def _check(self) -> RegimeMapConfig:
        if set(self.quadrants) != set(QUADRANTS):
            raise ValueError(f"quadrants muss genau {QUADRANTS} enthalten")
        for asset, vec in self.expectations.items():
            if set(vec) != set(QUADRANTS):
                raise ValueError(f"{asset}: Erwartungsvektor braucht alle vier Quadranten")
        return self


class Profile(StrictModel):
    """Anlegerprofil: Mischung aus Basis, weltweiten Aktien und Geldmarkt (E-116)."""

    label: str
    core: float = Field(ge=0, le=1)
    equity: float = Field(default=0.0, ge=0, le=1)
    cash: float = Field(default=0.0, ge=0, le=1)
    min_years: int = 5
    text: str = ""

    @model_validator(mode="after")
    def _check(self) -> Profile:
        if abs(self.core + self.equity + self.cash - 1.0) > 1e-9:
            raise ValueError(f"Profil {self.label}: Anteile müssen sich zu 1 summieren")
        return self


class BaseAllocationConfig(StrictModel):
    """Inhalt von ``base.yaml``: Risikoparität über vier Umfeldkörbe (Abschnitt 7.1)."""

    method: Literal["risk_parity_baskets"] = "risk_parity_baskets"
    baskets: dict[str, list[str]]
    split_doubles: bool = False  # Klassen in zwei Körben je Korb hälftig (E-202)
    covariance: dict[str, Any]
    black_litterman: dict[str, Any]
    outputs: dict[str, Any]
    constraints: dict[str, Any]
    profiles: dict[str, Profile] = Field(default_factory=dict)
    profile: str = "ausgeglichen"
    equity_mix: dict[str, float] = Field(default_factory=dict)
    equity_mix_history: dict[int, dict[str, float]] = Field(default_factory=dict)  # E-159
    quotas: dict[str, tuple[float, float]] = Field(default_factory=dict)  # E-160
    exclude: list[str] = Field(default_factory=list)
    equity_split: Literal["risiko", "markt", "einfach", "kompakt"] = "risiko"
    smallest_position: float = 0.03  # nur bei equity_split „einfach“
    compact_groups: list[list[str]] = Field(default_factory=list)  # nur bei „kompakt“
    compact_keep: dict[str, float] = Field(default_factory=dict)  # E-209
    world_fund: FundExample | None = None  # Beispiel für alle Aktienregionen in einem Fonds

    @model_validator(mode="after")
    def _check_numbers(self) -> BaseAllocationConfig:
        """Zahlen in den freien Abschnitten prüfen, damit Tippfehler sofort auffallen."""
        weights = self.outputs.get("target_weights", {})
        tilts = self.outputs.get("tilts", {})
        wanted = {
            "covariance.window_months": self.covariance.get("window_months"),
            "covariance.halflife_months": self.covariance.get("halflife_months"),
            **{f"outputs.tilts.{k}": tilts.get(k) for k in ("scale", "limit_pp", "limit_small_pp")},
            **{
                f"outputs.target_weights.{k}": weights.get(k)
                for k in (
                    "tracking_error_max",
                    "turnover_max_quarter",
                    "no_trade_band_pp",
                    "min_trade_pp",
                )
            },
            **{f"max_weight.{k}": v for k, v in self.constraints.get("max_weight", {}).items()},
        }
        for name, (low, high) in self.quotas.items():
            if not 0 <= low <= high <= 1:
                raise ValueError(f"quotas.{name}: erwartet wird 0 <= Minimum <= Maximum <= 1")
        for year, mix in self.equity_mix_history.items():
            if abs(sum(mix.values()) - 1.0) > 1e-6 or set(mix) != set(self.equity_mix):
                raise ValueError(f"equity_mix_history.{year}: gleiche Regionen, Summe 1 erwartet")
        for key, value in wanted.items():
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
                raise ValueError(f"{key} muss eine Zahl ab null sein, nicht „{value}“")
        return self

    @property
    def chosen_profile(self) -> Profile:
        """Gewähltes Profil; ohne Angabe die reine Basis."""
        return self.profiles.get(self.profile, Profile(label="Ausgeglichen", core=1.0))


class DebtInput(StrictModel):
    """Eine Rohreihe für den Schuldenstress-Score (Spezifikation 6.2).

    ``symbol`` ist eine Vorlage mit ``{iso2}`` (Länderkürzel des Tools, zugleich BIS-Kürzel)
    und ``{iso3}``; ``symbols_by_country`` ersetzt sie für einzelne Länder. Reihen mit
    höherer Frequenz werden zu Jahreswerten verdichtet (``aggregate``).
    """

    source: str
    symbol: str = ""
    symbols_by_country: dict[str, str] = Field(default_factory=dict)
    countries: list[str] | None = None
    panel: bool = False
    global_series: bool = False
    frequency: Literal["D", "M", "Q", "A"] = "A"
    aggregate: Literal["mean", "last", "sum"] = "mean"
    scale: float = 1.0
    scale_by_country: dict[str, float] = Field(default_factory=dict)
    publication_lag: PublicationLag = Field(default_factory=lambda: PublicationLag(months=4))
    historical: bool = False
    note: str = ""

    def symbol_for(self, country: str, iso3: str) -> str | None:
        """Symbol für ein Land oder ``None``, wenn die Reihe dort nicht vorgesehen ist."""
        if country in self.symbols_by_country:
            return self.symbols_by_country[country]
        if self.countries is not None and country not in self.countries:
            return None
        if not self.symbol:
            return None
        return self.symbol.format(iso2=country, iso3=iso3)


class DebtComponent(StrictModel):
    """Ein Bestandteil des Scores; die Formel steht im Code (features/debt_stress.py)."""

    label: str
    direction: Literal[1, -1] = 1
    weight: float = 1.0
    enabled: bool = True


class DebtRules(StrictModel):
    """Feste Regeln für die Phasen, die nicht allein aus dem Score folgen."""

    high_debt_percentile: float = 0.6
    deleveraging_pp: float = -10.0
    monetization_pp: float = 10.0


class DebtEpisode(StrictModel):
    """Historische Episode für die qualitative Plausibilisierung (6.2)."""

    country: str
    start: int
    end: int
    expected: list[str]
    note: str = ""


class DebtCalibration(StrictModel):
    """Kalibrierung der Phasenschwellen an der Verteilung des Scores (JST-Panel)."""

    quantiles: list[float] = Field(default_factory=lambda: [0.35, 0.60, 0.80])
    end_year: int = 2020


class DebtScoreConfig(StrictModel):
    """Messbarer Schuldenstress-Score je Land, 0 bis 100 (6.2)."""

    countries: list[str]
    iso3: dict[str, str]
    panel: list[str]
    start: str = "1960-01"
    panel_start_year: int = 1870
    min_components: int = 3
    min_components_phase: int = 6  # weniger Bestandteile: aktuell keine Phase (E-125)
    required_components: list[str] = Field(default_factory=list)
    min_reference: int = 30
    warn_if_phases_apart: int = 1
    inputs: dict[str, DebtInput]
    components: dict[str, DebtComponent]
    rules: DebtRules = Field(default_factory=DebtRules)
    calibration: DebtCalibration = Field(default_factory=DebtCalibration)
    thresholds: list[float] | None = None
    episodes: list[DebtEpisode] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self) -> DebtScoreConfig:
        missing = set(self.countries) - set(self.iso3)
        if missing:
            raise ValueError(f"debt_cycle.yaml: iso3 fehlt für {sorted(missing)}")
        if self.thresholds is not None and (
            len(self.thresholds) != 3 or sorted(self.thresholds) != self.thresholds
        ):
            raise ValueError("debt_cycle.yaml: thresholds braucht drei aufsteigende Werte")
        if len(self.calibration.quantiles) != 3:
            raise ValueError("debt_cycle.yaml: calibration.quantiles braucht drei Werte")
        return self


class DebtCycleConfig(StrictModel):
    """Inhalt von ``debt_cycle.yaml``: Score, manuelle Einschätzung und Overlay-Vektoren."""

    phases: list[str]
    lambda_by_phase: dict[str, float]
    overlay_strength: float = 1.0
    phase_source: Literal["manual_then_measured", "measured", "manual"] = "manual_then_measured"
    assessments: dict[str, dict[str, Any]]
    overlay_vectors: dict[str, dict[str, Any]]
    equity_countries: dict[str, list[str]] = Field(default_factory=dict)
    score: DebtScoreConfig

    @model_validator(mode="after")
    def _check(self) -> DebtCycleConfig:
        if len(self.phases) != 6:
            raise ValueError("debt_cycle.yaml: sechs Phasen erwartet (6.2)")
        if set(self.lambda_by_phase) != set(self.phases):
            raise ValueError("debt_cycle.yaml: lambda_by_phase muss jede Phase nennen")
        for country, entry in self.assessments.items():
            phase = entry.get("phase")
            if phase is not None and phase not in self.phases:
                raise ValueError(f"debt_cycle.yaml, {country}: unbekannte Phase {phase!r}")
        for episode in self.score.episodes:
            bad = set(episode.expected) - set(self.phases)
            if bad:
                raise ValueError(f"debt_cycle.yaml, Episode {episode.country}: {sorted(bad)}")
        return self


class BacktestConfig(StrictModel):
    """Inhalt von ``backtest.yaml``: Zeiträume, Kosten, Restriktionen (Abschnitt 8)."""

    periods: dict[str, Any]
    rebalancing: dict[str, Any]
    costs_bps: dict[str, float]
    benchmarks: dict[str, Any]
    placebo: dict[str, Any]
    robustness: dict[str, Any]


class AppConfig(StrictModel):
    """Gesamte Konfiguration eines Laufs."""

    universe: UniverseConfig
    sources: SourcesConfig
    indicators: IndicatorsConfig
    currency: CurrencyConfig
    regime_map: RegimeMapConfig
    base: BaseAllocationConfig
    debt_cycle: DebtCycleConfig
    backtest: BacktestConfig
    config_hash: str = ""

    @model_validator(mode="after")
    def _cross_checks(self) -> AppConfig:
        assets = set(self.universe.assets)
        unknown = set(self.regime_map.expectations) - assets
        if unknown:
            raise ValueError(f"regime_map.yaml nennt unbekannte Assetklassen: {sorted(unknown)}")
        missing = assets - set(self.regime_map.expectations)
        if missing:
            raise ValueError(f"regime_map.yaml fehlt für: {sorted(missing)}")
        for basket, members in self.base.baskets.items():
            bad = set(members) - assets
            if bad:
                raise ValueError(f"base.yaml, Korb {basket}: unbekannte Klassen {sorted(bad)}")
        known_sources = set(self.sources.sources)
        for key, item in self.debt_cycle.score.inputs.items():
            if source_base(item.source) not in known_sources:
                raise ValueError(f"debt_cycle.yaml, {key}: unbekannte Quelle {item.source}")
        for vector in self.debt_cycle.overlay_vectors.values():
            bad_assets = set(vector) - assets - {"unhedged_usd_cap"}
            if bad_assets:
                raise ValueError(f"debt_cycle.yaml: unbekannte Klassen {sorted(bad_assets)}")
        for key, indicator in self.indicators.indicators.items():
            unknown = set(indicator.derived_from) - set(self.indicators.indicators)
            if unknown:
                raise ValueError(
                    f"indicators.yaml, {key}: unbekannte Indikatoren {sorted(unknown)}"
                )
            bad_ind = {source_base(n) for n in indicator.symbols} - known_sources
            if bad_ind:
                raise ValueError(f"indicators.yaml, {key}: unbekannte Quellen {sorted(bad_ind)}")
        for key, asset in self.universe.assets.items():
            for seg in asset.segments:
                used = (
                    set(seg.symbols)
                    | set(seg.fallback_symbols)
                    | set(seg.yield_symbols)
                    | set(seg.cpi_symbols)
                )
                for comp in seg.components:
                    used |= set(comp.symbols)
                bad_src = {source_base(n) for n in used} - known_sources
                if bad_src:
                    raise ValueError(f"{key}/{seg.id}: unbekannte Quellen {sorted(bad_src)}")
        return self


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: YAML-Wurzel muss ein Objekt sein")
    return data


def config_hash(config_dir: Path) -> str:
    """SHA-256 über alle Konfigurationsdateien (Name und Inhalt, zeilenendeneutral)."""
    digest = hashlib.sha256()
    for name in CONFIG_FILES:
        path = config_dir / name
        digest.update(name.encode())
        if path.exists():
            digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def load_config(config_dir: Path) -> AppConfig:
    """Lädt und validiert alle YAML-Dateien aus ``config_dir``."""
    raw = {
        name.removesuffix(".yaml"): _load_yaml(config_dir / name)
        for name in CONFIG_FILES
        if (config_dir / name).exists()
    }
    missing = [n for n in CONFIG_FILES if n.removesuffix(".yaml") not in raw]
    if missing:
        raise FileNotFoundError(f"Konfigurationsdateien fehlen in {config_dir}: {missing}")
    return AppConfig(**raw, config_hash=config_hash(config_dir))
