"""Contamination score and m_contam. Thresholds come from calibration_window only (rule 9)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProbeFlags:
    """True = points to memory, False = clean, None = probe unavailable or uninformative."""

    recall: bool | None
    masking: bool | None
    counterfactual: bool | None
    token_probability: bool | None


@dataclass(frozen=True)
class Thresholds:
    reduce: float  # at or above: m_contam 0.5
    reject: float  # at or above: m_contam 0.0
    n_fit: int


def contamination_score(flags: ProbeFlags) -> float | None:
    """Share of available probes that flag the event. None when no probe is available."""
    values = [v for v in asdict(flags).values() if v is not None]
    return sum(values) / len(values) if values else None


def _quantile(sorted_values: list[float], q: float) -> float:
    pos = q * (len(sorted_values) - 1)
    low = int(pos)
    high = min(low + 1, len(sorted_values) - 1)
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (pos - low)


def quantile(values: list[float], q: float) -> float:
    if not values:
        raise ValueError("quantile of no values")
    return _quantile(sorted(values), q)


def fit_thresholds(scores: list[float], reduce_q: float, reject_q: float) -> Thresholds:
    """Fit on calibration scores. The two quantiles are set in config before any results."""
    if not reduce_q < reject_q:
        raise ValueError("reduce quantile must be below reject quantile")
    return Thresholds(quantile(scores, reduce_q), quantile(scores, reject_q), len(scores))


def m_contam(score: float, thresholds: Thresholds) -> float:
    if score >= thresholds.reject:
        return 0.0
    return 0.5 if score >= thresholds.reduce else 1.0


def save_thresholds(thresholds: Thresholds, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(thresholds), indent=2), encoding="utf-8")


def load_thresholds(path: Path) -> Thresholds:
    return Thresholds(**json.loads(path.read_text(encoding="utf-8")))
