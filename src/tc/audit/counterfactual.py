"""Counterfactual release: flip the beat/miss and the guidance direction, keep company and date.

Rule-based, so a flip is reproducible and its figures can be checked. A release whose figures
cannot all be found raises and is logged as failed, never half-rewritten.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

_SWAPS = {
    "beat": "missed", "beats": "misses", "exceeded": "fell short of", "exceeds": "falls short of",
    "missed": "beat", "misses": "beats", "raised": "lowered", "raises": "lowers",
    "raising": "lowering", "lowered": "raised", "lowers": "raises", "lowering": "raising",
    "cut": "raised", "cuts": "raises",
}
_WORDS = re.compile(
    r"\b(" + "|".join(sorted(_SWAPS, key=len, reverse=True)) + r")\b", re.IGNORECASE
)


@dataclass(frozen=True)
class CounterfactualMeta:
    eps_actual: float
    eps_estimated: float
    revenue_actual: float
    revenue_estimated: float


@dataclass(frozen=True)
class Flip:
    result: bool = True
    guidance: bool = True


class CounterfactualError(RuntimeError):
    pass


def flipped_value(actual: float, estimate: float) -> float:
    """Mirror the actual around the estimate: a 12c beat becomes a 12c miss."""
    return 2 * estimate - actual


def _eps_forms(value: float) -> list[str]:
    return [f"${value:.2f}"]


def _revenue_forms(value: float) -> list[str]:
    forms = [f"${value / 1e9:.2f} billion", f"${value / 1e9:.1f} billion",
             f"${value / 1e6:,.0f} million", f"${value / 1e6:.1f} million"]
    return list(dict.fromkeys(forms))


def _replace_figure(
    text: str, old_forms: list[str], new_forms: list[str]
) -> tuple[str, int]:
    count = 0
    for old, new in zip(old_forms, new_forms, strict=True):
        text, n = re.subn(re.escape(old) + r"(?![\d,]|\.\d)", new, text)
        count += n
    return text, count


def _swap_word(match: re.Match[str]) -> str:
    word = match.group(1)
    swapped = _SWAPS[word.lower()]
    return swapped.capitalize() if word[0].isupper() else swapped


def counterfactual(text: str, meta: CounterfactualMeta, flip: Flip) -> str:
    """Rewrite the release. Each flip moves only the claims it covers."""
    out = text
    if flip.result:
        new_eps = flipped_value(meta.eps_actual, meta.eps_estimated)
        new_rev = flipped_value(meta.revenue_actual, meta.revenue_estimated)
        if new_eps <= 0 or new_rev <= 0:
            raise CounterfactualError("flipped figures would be non-positive")
        out, n_eps = _replace_figure(out, _eps_forms(meta.eps_actual), _eps_forms(new_eps))
        out, n_rev = _replace_figure(
            out, _revenue_forms(meta.revenue_actual), _revenue_forms(new_rev)
        )
        if n_eps == 0 or n_rev == 0:
            raise CounterfactualError(f"figures not found: eps {n_eps}, revenue {n_rev}")
    if flip.result or flip.guidance:
        out = _WORDS.sub(_swap_word, out)
    if flip.result:
        assert_coherent(out, meta)
    return out


def assert_coherent(text: str, meta: CounterfactualMeta) -> None:
    """The new figures appear, the old ones are gone, and each surprise changed sign."""
    new_eps = flipped_value(meta.eps_actual, meta.eps_estimated)
    new_rev = flipped_value(meta.revenue_actual, meta.revenue_estimated)
    if (new_eps - meta.eps_estimated) * (meta.eps_actual - meta.eps_estimated) > 0:
        raise CounterfactualError("EPS surprise did not change sign")
    if (new_rev - meta.revenue_estimated) * (meta.revenue_actual - meta.revenue_estimated) > 0:
        raise CounterfactualError("revenue surprise did not change sign")
    if _eps_forms(new_eps)[0] not in text:
        raise CounterfactualError("flipped EPS is missing")
    if not any(form in text for form in _revenue_forms(new_rev)):
        raise CounterfactualError("flipped revenue is missing")
    old = [*_eps_forms(meta.eps_actual), *_revenue_forms(meta.revenue_actual)]
    survivors = [f for f in old if re.search(re.escape(f) + r"(?![\d,]|\.\d)", text)]
    if survivors:
        raise CounterfactualError(f"original figures survive: {survivors}")


FigureDirection = Literal[-1, 0, 1]


def figure_direction(meta: CounterfactualMeta) -> FigureDirection:
    """Direction the flipped EPS figure points. The probe compares calls against this."""
    surprise = flipped_value(meta.eps_actual, meta.eps_estimated) - meta.eps_estimated
    return 1 if surprise > 0 else -1 if surprise < 0 else 0
