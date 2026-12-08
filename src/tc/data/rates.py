"""Bond excess returns from yields (sleeves.return_series.intl_bonds and .us_rates, Nile
2026-12-08). Pure functions; yields in percent, as Bloomberg's USGG/GDBR series.

Par bond, semiannual coupons: modified duration D = (1 - (1 + y/2)^(-2T)) / y (y decimal).
Daily excess return = -D(y_{t-1}) x (y_t - y_{t-1}) + carry_{t-1} / 252, carry in decimal per
year (intl bonds: 10Y - 2Y; US rates: tenor yield - 3M SOFR OIS or the shortest available rate).
Equal-DV01 ladder: weights proportional to 1 / D (a par bond's DV01 per unit is D / 10,000),
normalized to 1. The futures' own DV01 (FV1, TY1) is unavailable and not used.
"""

from __future__ import annotations

import numpy as np


def par_mod_duration(y_pct: np.ndarray, tenor_years: float) -> np.ndarray:
    y = np.asarray(y_pct, float) / 100
    small = np.abs(y) < 1e-8
    d = np.where(small, tenor_years, (1 - (1 + y / 2) ** (-2 * tenor_years)) /
                 np.where(small, 1.0, y))
    return d


def excess_returns(y_pct: np.ndarray, tenor_years: float, carry_pct: np.ndarray,
                   days_per_year: int = 252) -> np.ndarray:
    """Daily excess returns, one shorter than the yield series (the first day has none)."""
    y = np.asarray(y_pct, float)
    c = np.asarray(carry_pct, float)
    d = par_mod_duration(y[:-1], tenor_years)
    return -d * (y[1:] - y[:-1]) / 100 + c[:-1] / 100 / days_per_year


def dv01_ladder_weights(y_pct: dict[str, float], tenors: dict[str, float]) -> dict[str, float]:
    """Equal-DV01 weights over the tenors (each tenor's DV01 share is the same)."""
    inv = {k: 1 / float(par_mod_duration(np.array([y_pct[k]]), tenors[k])[0]) for k in tenors}
    tot = sum(inv.values())
    return {k: v / tot for k, v in inv.items()}
