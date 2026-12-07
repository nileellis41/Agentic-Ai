"""Step B: option structures, their expected P&L under the move forecast, and realized P&L.

A structure is a list of legs on the event's chain snapshot. At the reaction-day exit a leg is
worth intrinsic if it expires that day, else Black-76 at the post-event diffusive vol (the
market's own diffusive estimate from the T2/T3 split when available, else pre-event realized).
The signed move is symmetric: S_exit = S * exp(+/-|x|), |x| drawn from the calibrated forecast
quantiles with an exponential tail past q90. Costs use the same CostModel as every baseline,
on entry and exit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from tc.eventvol.costs import MULTIPLIER, CostModel
from tc.pricing import black76 as b

YEAR_DAYS = 365.0


@dataclass(frozen=True)
class Leg:
    tenor: str  # T2 | T3
    strike: float
    right: str  # call | put
    qty: int  # +1 long, -1 short
    entry_px: float
    exit_open15: float | None
    exit_close: float | None
    expires_on_reaction: bool
    t_rem_years: float  # from the reaction close to expiry
    n_rem: int  # sessions from the reaction close to expiry


@dataclass(frozen=True)
class Structure:
    name: str
    legs: tuple[Leg, ...]
    short_vol: bool

    def debit(self) -> float:
        """Per share; negative = net credit."""
        return sum(leg.qty * leg.entry_px for leg in self.legs)


# --- the forecast distribution -------------------------------------------------------------

P_GRID = np.linspace(0.005, 0.995, 100)


def abs_move_samples(q10: float, q25: float, q50: float, q75: float, q90: float) -> np.ndarray:
    """|x| at P_GRID: linear between the forecast quantiles (0 at p=0), exponential tail
    beyond q90 with the scale implied by the q75-q90 spacing."""
    ps = [0.0, 0.10, 0.25, 0.50, 0.75, 0.90]
    qs = [0.0, q10, q25, q50, q75, q90]
    beta = max(q90 - q75, 1e-6) / math.log(2.5)
    out = []
    for p in P_GRID:
        if p <= 0.90:
            out.append(float(np.interp(p, ps, qs)))
        else:
            out.append(q90 + beta * math.log(0.10 / (1 - p)))
    return np.array(out)


# --- valuation -----------------------------------------------------------------------------

def leg_value_at_exit(leg: Leg, s_exit: np.ndarray, diff_var_day: float) -> np.ndarray:
    if leg.expires_on_reaction or leg.t_rem_years <= 0:
        return (np.maximum(s_exit - leg.strike, 0.0) if leg.right == "call"
                else np.maximum(leg.strike - s_exit, 0.0))
    sigma = math.sqrt(max(diff_var_day, 1e-10) * max(leg.n_rem, 1) / leg.t_rem_years)
    return np.array([b.price(leg.right, float(s), leg.strike, leg.t_rem_years, sigma, 1.0)
                     for s in s_exit])


def pnl_per_unit(st: Structure, exit_vals: list[np.ndarray], cm: CostModel) -> np.ndarray:
    """Dollar P&L of one unit (each leg 1 contract x qty) for each exit scenario."""
    total = np.zeros_like(exit_vals[0])
    for leg, v in zip(st.legs, exit_vals, strict=True):
        side = 1 if leg.qty > 0 else -1
        open_px = cm.fill(leg.entry_px, side)
        close_px = np.array([cm.fill(float(x), -side) for x in v])
        total += side * (close_px - open_px) * MULTIPLIER * abs(leg.qty)
    commission = 2 * cm.commission_per_contract * sum(abs(leg.qty) for leg in st.legs)
    return total - commission


@dataclass(frozen=True)
class Valuation:
    ev: float  # expected $ per unit
    risk: float  # $ per unit: max(CVaR95 loss, debit paid, defined max loss)
    score: float  # ev / risk


def value(st: Structure, spot: float, abs_moves: np.ndarray, diff_var_day: float,
          cm: CostModel) -> Valuation:
    s_exit = np.concatenate([spot * np.exp(abs_moves), spot * np.exp(-abs_moves)])
    pnl = pnl_per_unit(st, [leg_value_at_exit(leg, s_exit, diff_var_day) for leg in st.legs], cm)
    ev = float(np.mean(pnl))
    tail = np.sort(pnl)[: max(1, len(pnl) // 20)]
    cvar = -float(np.mean(tail))
    risk = max(cvar, st.debit() * MULTIPLIER, defined_max_loss(st) or 0.0, 1e-6)
    return Valuation(ev, risk, ev / risk)


def defined_max_loss(st: Structure) -> float | None:
    """Iron fly / condor on one expiry: widest wing minus net credit (per unit, dollars)."""
    if not st.name.startswith(("short_ifly", "short_condor")):
        return None
    calls = sorted(leg.strike for leg in st.legs if leg.right == "call")
    puts = sorted(leg.strike for leg in st.legs if leg.right == "put")
    width = max(calls[-1] - calls[0], puts[-1] - puts[0])
    return (width + st.debit()) * MULTIPLIER  # debit < 0 for a credit


def realized_pnl(st: Structure, exit_: str, cm: CostModel) -> float | None:
    vals = []
    for leg in st.legs:
        v = leg.exit_close if exit_ == "close" else leg.exit_open15
        if v is None:
            return None
        vals.append(np.array([v]))
    return float(pnl_per_unit(st, vals, cm)[0])
