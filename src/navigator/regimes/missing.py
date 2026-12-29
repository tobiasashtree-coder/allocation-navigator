"""Schätzung von HMM und Mischmodell mit fehlenden Merkmalen (E-122).

Viele Merkmale beginnen erst Jahrzehnte nach dem Start der Historie. Wer Lücken durch null
ersetzt, erzeugt lange Strecken ohne Schwankung; das Modell hält sie für eigene Regime. Hier zählt
ein fehlender Wert gar nicht: Bei diagonaler Kovarianz entfällt sein Beitrag zur Log-Dichte und zu
den Schätzern.

Zwei schwache Vorannahmen halten die Schätzung stabil, beide unabhängig von den Daten festgelegt:

- je Zustand und Merkmal eine gedachte Beobachtung mit Mittelwert 0 und Varianz 1 (z-Werte),
- je Paar von Zuständen ein gedachter Übergang, damit jeder Zustand erreichbar bleibt.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from hmmlearn.base import BaseHMM
from hmmlearn.hmm import GaussianHMM
from scipy.special import logsumexp
from sklearn.cluster import KMeans

PSEUDO_OBSERVATIONS = 1.0
PSEUDO_TRANSITIONS = 1.0


def log_density_terms(x: np.ndarray, means: np.ndarray, variances: np.ndarray) -> np.ndarray:
    """Beitrag je Beobachtung, Zustand und Merkmal zur Log-Dichte; fehlende Werte = 0."""
    diff = x[:, None, :] - means[None, :, :]
    terms = -0.5 * (np.log(2.0 * np.pi * variances)[None] + diff**2 / variances[None])
    out: np.ndarray = np.where(np.isnan(terms), 0.0, terms)
    return out


def _estimate(
    weight: np.ndarray, first: np.ndarray, second: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Mittelwert und Varianz aus gewichteten Summen über vorhandene Werte plus Vorannahme."""
    total = weight + PSEUDO_OBSERVATIONS
    means = first / total
    variances = (second + PSEUDO_OBSERVATIONS) / total - means**2
    return means, np.maximum(variances, 1e-3)


class MissingGaussianHMM(GaussianHMM):
    """Gaußsches HMM (diagonal), das fehlende Merkmale auslässt.

    ``hmmlearn`` prüft Eingaben auf NaN. Deshalb trägt ``x`` hier die gefüllten Werte und dahinter
    die Maske vorhandener Werte (``pack``).
    """

    @staticmethod
    def pack(x: np.ndarray) -> np.ndarray:
        """Werte und Maske nebeneinander."""
        return np.hstack([np.nan_to_num(x), (~np.isnan(x)).astype(float)])

    @staticmethod
    def _split(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        d = x.shape[1] // 2
        return x[:, :d], x[:, d:]

    def _check_and_set_n_features(self, x: np.ndarray) -> None:
        self.n_features = x.shape[1] // 2

    def _init(self, x: np.ndarray, lengths: Any = None) -> None:
        values, mask = self._split(x)
        BaseHMM._init(self, values, lengths)
        kmeans = KMeans(n_clusters=self.n_components, random_state=self.random_state, n_init=10)
        self.means_ = kmeans.fit(values).cluster_centers_
        _, variances = _estimate(mask.sum(0), values.sum(0), (values**2).sum(0))
        self._covars_ = np.tile(variances, (self.n_components, 1))

    def _compute_log_likelihood(self, x: np.ndarray) -> np.ndarray:
        values, mask = self._split(x)
        raw = np.where(mask > 0, values, np.nan)
        out: np.ndarray = log_density_terms(raw, self.means_, self._covars_).sum(axis=2)
        return out

    def _initialize_sufficient_statistics(self) -> dict[str, Any]:
        stats: dict[str, Any] = BaseHMM._initialize_sufficient_statistics(self)
        for key in ("weight", "first", "second"):
            stats[key] = np.zeros((self.n_components, self.n_features))
        return stats

    def _accumulate_sufficient_statistics(
        self, stats: Any, x: Any, lattice: Any, posteriors: Any, fwd: Any, bwd: Any
    ) -> None:
        BaseHMM._accumulate_sufficient_statistics(self, stats, x, lattice, posteriors, fwd, bwd)
        values, mask = self._split(x)
        stats["weight"] += posteriors.T @ mask
        stats["first"] += posteriors.T @ values
        stats["second"] += posteriors.T @ values**2

    def _do_mstep(self, stats: Any) -> None:
        BaseHMM._do_mstep(self, stats)
        self.means_, self._covars_ = _estimate(stats["weight"], stats["first"], stats["second"])


def fit_mixture(
    x: np.ndarray, k: int, seed: int, max_iter: int, tol: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """Mischmodell ohne Zeitdynamik (EM); liefert Mittel, Varianzen, Gewichte, Log-Likelihood."""
    values, mask = np.nan_to_num(x), (~np.isnan(x)).astype(float)
    labels = KMeans(n_clusters=k, random_state=seed, n_init=1).fit(values).labels_
    resp = np.eye(k)[labels]
    last = -np.inf
    for _ in range(max_iter):
        weights = (resp.sum(0) + 1.0) / (len(x) + k)
        means, variances = _estimate(resp.T @ mask, resp.T @ values, resp.T @ values**2)
        log_p = log_density_terms(x, means, variances).sum(axis=2) + np.log(weights)
        norm = logsumexp(log_p, axis=1, keepdims=True)
        resp = np.exp(log_p - norm)
        loglik = float(norm.sum())
        if abs(loglik - last) < tol * len(x):
            break
        last = loglik
    return means, variances, weights, loglik
