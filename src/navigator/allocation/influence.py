"""Makro-Einfluss: wie stark die Regime-Sicht die Zielgewichte bewegt (E-109).

Auf dem Weg vom Regime zum Gewicht geht Einfluss an drei Stellen verloren, die nichts mit dem
Inhalt der Makrosicht zu tun haben:

1. **Mittelung:** Der Achsen-Score ist ein Mittel vieler z-Werte. Sein typischer Ausschlag ist
   deshalb deutlich kleiner als 1, obwohl die Umrechnung in Wahrscheinlichkeiten von 1 ausgeht.
   ``standardize`` teilt den Score durch seinen bis dahin üblichen Ausschlag.
2. **Doppelte Vorsicht:** Ist Methode A unsicher, ist ihr Signal schon klein. Der Vergleich der
   Wahrscheinlichkeiten senkt es dann ein zweites Mal. ``direction`` fragt stattdessen, ob beide
   Methoden dieselben *Anlagen* bevorzugen.
3. **Maßstab:** ``scale`` legt fest, wie viel der Grenze je Klasse ein Signal nutzt.

Die Grenzen je Klasse und der höchste Tracking Error gelten auf jeder Stufe.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from navigator.allocation.chain import NEUTRAL
from navigator.config import QUADRANTS, AppConfig
from navigator.regimes.rules import quadrant_probabilities

MIN_MONTHS = 60


@dataclass(frozen=True)
class Level:
    """Eine Stufe des Makro-Einflusses."""

    key: str
    label: str
    standardize: bool = False
    agreement: str = "probabilities"  # oder "direction"
    scale: float = 1.0


def levels(config: AppConfig) -> dict[str, Level]:
    """Stufen laut ``base.yaml``; die erste ist die Fassung aus der Spezifikation."""
    raw = config.base.outputs.get("influence", {}).get("levels")
    raw = raw or {"zurueckhaltend": {"label": "Zurückhaltend"}}  # ältere Konfiguration
    return {str(k): Level(key=str(k), **v) for k, v in raw.items()}


def split_level(variant: str) -> tuple[str, str | None]:
    """``ab@stark`` → (``ab``, ``stark``)."""
    name, _, level = variant.partition("@")
    return name, level or None


def standardized_scores(scores: pd.DataFrame, min_months: int = MIN_MONTHS) -> pd.DataFrame:
    """Scores geteilt durch ihren üblichen Ausschlag (Effektivwert) bis zum jeweiligen Monat.

    Expandierendes Fenster, kein Blick nach vorn. Bis ``min_months`` Werte vorliegen, bleibt der
    Score unverändert.
    """
    usual = (scores**2).expanding(min_periods=min_months).mean() ** 0.5
    return scores / usual.where(usual > 1e-9).fillna(1.0)


def level_probabilities(scores: pd.DataFrame, k: float, standardize: bool) -> pd.DataFrame:
    """Quadranten-Wahrscheinlichkeiten der Methode A (Spalten ``p_<Quadrant>``)."""
    used = standardized_scores(scores) if standardize else scores
    return quadrant_probabilities(used["growth"], used["inflation"], k).add_prefix("p_")


CONTRADICTION = 0.3
"""Kosinus unter −0,3 heißt „entgegengesetzte Richtungen“, wie im Lagetext (E-152, E-173)."""


def direction_agreement(
    expectations: np.ndarray, limits: np.ndarray, probs_a: np.ndarray, probs_b: np.ndarray
) -> float:
    """Zeigen A und B für die Anlagen in dieselbe Richtung? 1 = gleich, ½ = ohne Bezug, 0 = gegen.

    Verglichen werden die Anpassungen, die jede Methode allein vornehmen würde (Kosinus der
    beiden Vektoren). Wie sicher sich eine Methode ist, spielt keine Rolle: Das steckt bereits
    in der Größe des Signals. Hat eine Methode keine Sicht, ist der Wert ½.
    """
    a = expectations @ (probs_a - NEUTRAL) * limits
    b = expectations @ (probs_b - NEUTRAL) * limits
    size = float(np.linalg.norm(a) * np.linalg.norm(b))
    cosine = float(a @ b) / size if size > 1e-12 else 0.0
    return float(np.clip((1.0 + cosine) / 2.0, 0.0, 1.0))


def agreed_strength(probs_a: np.ndarray, probs_b: np.ndarray) -> float:
    """Überzeugung zweier Wahrscheinlichkeitsvektoren (E-152), wie ``regimes.compare.conviction``.

    Der kleinere Wert aus Ähnlichkeit und gemeinsamer Richtung der Abweichungen von 25 %.
    """
    a, b = probs_a - NEUTRAL, probs_b - NEUTRAL
    size = float(np.linalg.norm(a) * np.linalg.norm(b))
    cosine = float(a @ b) / size if size > 1e-12 else 0.0
    overlap = 1.0 - 0.5 * float(np.abs(probs_a - probs_b).sum())
    return float(np.clip(min(overlap, (1.0 + cosine) / 2.0), 0.0, 1.0))


def combined_strength(
    expectations: np.ndarray, limits: np.ndarray, probs_a: np.ndarray, probs_b: np.ndarray
) -> float:
    """Stärke der Stufen „Ausgewogen“ und „Stark“ (E-132).

    Der größere Wert aus gemeinsamer Richtung bei den Anlagen und Ähnlichkeit der
    Wahrscheinlichkeiten; „Zurückhaltend“ nutzt den kleineren (E-152). Zeigen die Methoden bei den
    Anlagen gegeneinander, geht die Stärke stetig auf den Wert von „Zurückhaltend“ zurück und
    erreicht ihn ab einem Kosinus von −0,3 (E-173, Spezifikation 5.4). Bei gleichen
    Wahrscheinlichkeiten bremst eine höhere Stufe deshalb nie stärker.
    """
    overlap = 1.0 - 0.5 * float(np.abs(probs_a - probs_b).sum())
    direction = direction_agreement(expectations, limits, probs_a, probs_b)
    share = float(np.clip(1.0 + (2.0 * direction - 1.0) / CONTRADICTION, 0.0, 1.0))
    return share * max(direction, overlap) + (1.0 - share) * agreed_strength(probs_a, probs_b)


def as_vector(probs: pd.Series | None) -> np.ndarray | None:
    """Wahrscheinlichkeiten als normierter Vektor; ``None`` bei fehlenden Werten."""
    if probs is None:
        return None
    values = probs.reindex(list(QUADRANTS)).to_numpy(dtype=float)
    if np.isnan(values).any() or values.sum() <= 0:
        return None
    return np.asarray(values / values.sum())
