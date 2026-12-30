"""Vergleich der Methoden A und B, Begründung der Abweichungen, Überzeugung (Abschnitt 5.2–5.4).

- **Getrennte Darstellung:** Übereinstimmungsquote über die Historie und Kreuztabelle (wie oft
  A Regime X sieht, während B Regime Y sieht).
- **Begründung je Monat:** Für A die Beiträge der Indikatoren zum Score; für B die Zerlegung
  der Log-Likelihood-Differenz zwischen den beiden wahrscheinlichsten Zuständen je Merkmal
  (bei diagonaler Kovarianz exakt summierbar). Daraus entsteht ein Satz nach fester Vorlage.
- **Überzeugung:** der kleinere Wert aus Ähnlichkeit (1 minus Totalvariationsdistanz der beiden
  Wahrscheinlichkeitsvektoren) und gemeinsamer Richtung (E-152).
  Verglichen wird B mit Methode A insgesamt, die auch die Richtung vorgibt (E-108).
  Je ähnlicher A und B, desto größer die später zulässigen aktiven Abweichungen.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from navigator.config import QUADRANTS
from navigator.features.scores import GLOBAL, Scores
from navigator.regimes.hmm import MethodBResult
from navigator.regimes.rules import LABELS

STATE_LABELS = {**LABELS, "financial_stress": "Finanzstress"}

NEUTRAL = 1.0 / len(QUADRANTS)

FEATURE_LABELS = {
    "stock_bond_corr_change_6m": "Gleichlauf von Aktien und Anleihen",
    "equity_vol_change_6m": "Schwankung der Aktien",
    "real_yield_change_6m": "Realrenditen",
    "credit_spread_change_6m": "Kreditspreads",
}


def direction(probs_a: pd.DataFrame, probs_b: pd.DataFrame) -> pd.Series:
    """Gemeinsame Richtung je Monat: 1 = gleich, ½ = ohne Bezug, 0 = entgegengesetzt.

    Kosinus der Abweichungen von der neutralen Sicht (25 % je Umfeld), auf 0 bis 1 gebracht. Hat
    eine Methode keine Sicht, ist der Wert ½.
    """
    a = probs_a[list(QUADRANTS)] - NEUTRAL
    b = probs_b[list(QUADRANTS)] - NEUTRAL
    size = np.sqrt((a**2).sum(axis=1, min_count=4) * (b**2).sum(axis=1, min_count=4))
    cosine = ((a * b).sum(axis=1, min_count=4) / size.where(size > 1e-12)).where(size > 1e-12, 0.0)
    return ((1.0 + cosine) / 2.0).clip(0.0, 1.0).where(size.notna())


def conviction(probs_a: pd.DataFrame, probs_b: pd.DataFrame) -> pd.Series:
    """Der kleinere Wert aus Ähnlichkeit der Wahrscheinlichkeiten und gemeinsamer Richtung (E-152).

    Die Ähnlichkeit allein (1 − Totalvariationsdistanz) ist auch dann hoch, wenn Methode A unsicher
    ist und B in die Gegenrichtung zeigt.
    """
    a = probs_a[list(QUADRANTS)]
    b = probs_b[list(QUADRANTS)]
    tv = 0.5 * (a - b).abs().sum(axis=1, min_count=4)
    value = np.minimum(1.0 - tv, direction(probs_a, probs_b))
    return value.where(a.notna().all(axis=1) & b.notna().all(axis=1))


def agreement(regime_a: pd.Series, regime_b: pd.Series) -> tuple[float, pd.DataFrame]:
    """Übereinstimmungsquote und Kreuztabelle (Zeilen A, Spalten B) über gemeinsame Monate."""
    joined = pd.concat([regime_a.rename("A"), regime_b.rename("B")], axis=1).dropna()
    if joined.empty:
        return float("nan"), pd.DataFrame()
    rate = float((joined["A"] == joined["B"]).mean())
    table = pd.crosstab(
        joined["A"].map(LABELS).rename("Methode A"), joined["B"].map(LABELS).rename("Methode B")
    )
    return rate, table


def _num(value: float, digits: int) -> str:
    """Zahl mit Vorzeichen und deutschem Dezimalkomma."""
    return f"{value:+.{digits}f}".replace(".", ",")


def feature_name(key: str, names: dict[str, str]) -> str:
    """Kurzer lesbarer Name eines Merkmals (ohne Klammerzusatz)."""
    if key in FEATURE_LABELS:
        return FEATURE_LABELS[key]
    return names.get(key, key).split(" (")[0]


def describe(key: str, value: float, names: dict[str, str]) -> str:
    """Merkmal der Methode B mit seiner Veränderung in Worten.

    Alle Merkmale messen Veränderungen als z-Wert. Bei umgekehrt gezählten Indikatoren
    (Arbeitslosenquote) zählt für den Text die Richtung der Größe selbst.
    """
    if "invertiert" in names.get(key, ""):
        value = -value
    strong = "deutlich " if abs(value) >= 1 else ""
    if abs(value) < 0.25:
        trend = "kaum verändert"
    elif key in FEATURE_LABELS:
        trend = strong + ("gestiegen" if value > 0 else "gesunken")
    else:
        trend = strong + ("höher als üblich" if value > 0 else "niedriger als üblich")
    return f"{feature_name(key, names)} ({trend})"


def describe_a(key: str, axis: str, contribution: float, names: dict[str, str]) -> str:
    """Indikator der Methode A und wohin er seine Achse zieht."""
    noun = "Wachstum" if axis == "growth" else "Inflation"
    return f"{feature_name(key, names)} ({noun} {'höher' if contribution > 0 else 'niedriger'})"


def b_drivers(result: MethodBResult, when: pd.Timestamp, top: int = 2) -> pd.DataFrame:
    """Merkmale, die den wahrscheinlichsten Zustand gegenüber dem zweiten stützen."""
    fit_date = result.model_of.get(when)
    if fit_date is None or pd.isna(fit_date) or when not in result.features.index:
        return pd.DataFrame()
    params = result.models[fit_date]
    probs = result.state_probs.loc[when].to_numpy(dtype=float)
    order = np.argsort(probs)[::-1]
    first, second = int(order[0]), int(order[1])
    x = result.features.loc[when].to_numpy(dtype=float)
    diff = params.feature_loglik(x, first) - params.feature_loglik(x, second)
    table = pd.DataFrame(
        {
            "Merkmal": result.features.columns,
            "Wert": x,
            "Beitrag": diff,
        }
    ).sort_values("Beitrag", ascending=False)
    table.attrs["first"] = result.names[fit_date][first]
    table.attrs["second"] = result.names[fit_date][second]
    # Vorsprung insgesamt = aktuelle Merkmale + Gedächtnis (Vormonat und Übergänge)
    lead = float(np.log(max(probs[first], 1e-300)) - np.log(max(probs[second], 1e-300)))
    table.attrs["memory"] = lead - float(np.nansum(diff))
    table.attrs["lead"] = lead
    return table.head(top) if top else table


QUADRANT_SIGNS = {
    "disinflationary_boom": {"growth": 1, "inflation": -1},
    "reflation": {"growth": 1, "inflation": 1},
    "stagflation": {"growth": -1, "inflation": 1},
    "deflationary_bust": {"growth": -1, "inflation": -1},
}
"""Richtung von Wachstum und Inflation in jedem Umfeld."""


def a_drivers(
    scores: Scores,
    when: pd.Timestamp,
    region: str,
    regime: str,
    top: int = 2,
    against: bool = False,
) -> pd.DataFrame:
    """Indikatoren, die ``regime`` am stärksten stützen; mit ``against`` die Gegenargumente (E-177).

    Ein Indikator stützt ein Umfeld, wenn er seine Achse in dessen Richtung zieht.
    """
    signs = QUADRANT_SIGNS[regime]
    rows = []
    for axis in ("growth", "inflation"):
        for key, value in scores.contributions(when, region, axis).items():
            rows.append({"Merkmal": key, "Achse": axis, "Beitrag": float(value)})
    table = pd.DataFrame(rows)
    if table.empty:
        return table
    support = table["Beitrag"] * table["Achse"].map(signs) * (-1.0 if against else 1.0)
    table["Betrag"] = support
    return table[support > 1e-9].sort_values("Betrag", ascending=False).head(top)


MONTHS = [
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
]


def since(labels: pd.Series, when: pd.Timestamp) -> pd.Timestamp:
    """Erster Monat, seit dem die Aussage ohne Unterbrechung gilt; nur Werte bis ``when``."""
    past = labels.loc[:when].dropna()
    changed = past != past.iloc[-1]
    start = past.index[-1] if not len(past) else past.index[0]
    if changed.any():
        start = past.index[int(np.flatnonzero(changed.to_numpy())[-1]) + 1]
    return pd.Timestamp(start)


def memory_text(result: MethodBResult, when: pd.Timestamp, drivers: pd.DataFrame) -> str:
    """Satz zum Gedächtnis des Modells, wenn es mehr zählt als die aktuellen Daten (E-145)."""
    memory, lead = drivers.attrs.get("memory", 0.0), drivers.attrs.get("lead", 0.0)
    if lead <= 0 or memory <= 0.5 * lead:
        return ""
    start = since(result.label, when)
    if start == when:
        return "Hauptgrund ist die Lage im Vormonat, denn das Modell wechselt nur langsam. "
    return (
        f"Hauptgrund ist das Gedächtnis des Modells: Es steht seit {MONTHS[start.month - 1]} "
        f"{start.year} dort und wechselt nur bei deutlichen Gegenbelegen. "
    )


def explanation(
    when: pd.Timestamp,
    regime_a: str | None,
    scores: Scores,
    result: MethodBResult,
    names: dict[str, str],
    region: str = GLOBAL,
) -> str:
    """Begründung als Satz nach fester Vorlage."""
    label_b = result.label.get(when)
    if regime_a is None or label_b is None or pd.isna(label_b):
        return ""
    drivers_b = b_drivers(result, when)
    supporting = drivers_b[drivers_b["Beitrag"] > 0] if len(drivers_b) else drivers_b
    drivers_a = a_drivers(scores, when, region, regime_a)
    contrary = a_drivers(scores, when, region, regime_a, 1, against=True)
    b_text = " und ".join(
        describe(row.Merkmal, row.Wert, names) for row in supporting.itertuples(index=False)
    )
    b_text = b_text or "zurzeit kein einzelnes Merkmal"
    a_text = " und ".join(
        describe_a(row.Merkmal, row.Achse, row.Beitrag, names)
        for row in drivers_a.itertuples(index=False)
    )
    a_text = a_text or "zurzeit kein einzelner Indikator"
    if len(contrary):
        row = contrary.iloc[0]
        a_text += (
            f". Bei A spricht dagegen: {describe_a(row.Merkmal, row.Achse, row.Beitrag, names)}"
        )
    b_name, a_name = STATE_LABELS[label_b], LABELS[regime_a]
    memory = memory_text(result, when, drivers_b)
    if result.regime.get(when) == regime_a:
        return (
            f"A und B sehen „{a_name}“. {memory}Aus den aktuellen Daten spricht bei B dafür: "
            f"{b_text}; bei A: {a_text}."
        )
    return (
        f"B sieht „{b_name}“. {memory}Aus den aktuellen Daten spricht dafür: {b_text}. "
        f"A führt als bestätigtes Umfeld „{a_name}“. Dafür spricht: {a_text}. Ein Wechsel "
        "zählt bei A erst, wenn er anhält; "
        "das zurzeit wahrscheinlichste Umfeld kann deshalb ein anderes sein."
    )
