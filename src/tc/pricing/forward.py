"""Forward from put-call parity (no dividend model needed) and the continuous risk-free rate."""

from __future__ import annotations

import math


def parity_forward(call: float, put: float, k: float, df: float) -> float:
    """C - P = DF (F - K)  =>  F = K + (C - P) / DF."""
    return k + (call - put) / df


def continuous_rate(yield_pct: float) -> float:
    """FRED constant-maturity yield in percent -> continuously compounded rate."""
    return math.log1p(yield_pct / 100.0)


def interp_rate(days: float, r_1m: float, r_3m: float) -> float:
    """Linear in tenor between 30 and 91 days, flat outside."""
    if days <= 30:
        return r_1m
    if days >= 91:
        return r_3m
    w = (days - 30) / (91 - 30)
    return r_1m + w * (r_3m - r_1m)
