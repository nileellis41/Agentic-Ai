"""Black-76 on a forward, discounted. The baseline pricing model for short-dated ATM options:
early exercise is ignored, so deep ITM or dividend-straddling legs are flagged upstream."""

from __future__ import annotations

import math
from typing import Literal

Right = Literal["call", "put"]

SIGMA_LO = 1e-4
SIGMA_HI = 5.0
MAX_ITER = 200
PRICE_TOL = 1e-10


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def price(right: Right, f: float, k: float, t: float, sigma: float, df: float) -> float:
    """Discounted Black-76 price. t in years, df = exp(-r t)."""
    if t <= 0 or sigma <= 0:
        intrinsic = max(f - k, 0.0) if right == "call" else max(k - f, 0.0)
        return df * intrinsic
    sd = sigma * math.sqrt(t)
    d1 = (math.log(f / k) + 0.5 * sd * sd) / sd
    d2 = d1 - sd
    if right == "call":
        return df * (f * norm_cdf(d1) - k * norm_cdf(d2))
    return df * (k * norm_cdf(-d2) - f * norm_cdf(-d1))


def delta(right: Right, f: float, k: float, t: float, sigma: float) -> float:
    """Forward delta (undiscounted), used to locate 25-delta strikes."""
    sd = sigma * math.sqrt(t)
    d1 = (math.log(f / k) + 0.5 * sd * sd) / sd
    return norm_cdf(d1) if right == "call" else norm_cdf(d1) - 1.0


class IvError(ValueError):
    """Price outside no-arbitrage bounds, or bad inputs. The reason is recorded, never imputed."""


def implied_vol(right: Right, px: float, f: float, k: float, t: float, df: float) -> float:
    """Bisection on sigma (price is monotone in sigma). Raises IvError outside the bounds."""
    if t <= 0 or f <= 0 or k <= 0 or df <= 0:
        raise IvError("non-positive input")
    lo_px = price(right, f, k, t, SIGMA_LO, df)
    hi_px = price(right, f, k, t, SIGMA_HI, df)
    if not lo_px - PRICE_TOL <= px <= hi_px + PRICE_TOL:
        raise IvError("price outside bounds")
    lo, hi = SIGMA_LO, SIGMA_HI
    for _ in range(MAX_ITER):
        mid = 0.5 * (lo + hi)
        if price(right, f, k, t, mid, df) < px:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-9:
            break
    return 0.5 * (lo + hi)


def straddle_implied_vol(px: float, f: float, k: float, t: float, df: float) -> float:
    """IV from the call+put sum at one strike (less noisy than either leg)."""
    def s(sig: float) -> float:
        return price("call", f, k, t, sig, df) + price("put", f, k, t, sig, df)
    if t <= 0 or f <= 0 or k <= 0 or df <= 0:
        raise IvError("non-positive input")
    if not s(SIGMA_LO) - PRICE_TOL <= px <= s(SIGMA_HI) + PRICE_TOL:
        raise IvError("price outside bounds")
    lo, hi = SIGMA_LO, SIGMA_HI
    for _ in range(MAX_ITER):
        mid = 0.5 * (lo + hi)
        if s(mid) < px:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-9:
            break
    return 0.5 * (lo + hi)
