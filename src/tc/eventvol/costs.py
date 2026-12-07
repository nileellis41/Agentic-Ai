"""Option trade costs and straddle P&L. Costs hit every leg on entry AND on exit.

With no historical quotes, the half-spread is a haircut: a share of each leg's premium (the
sensitivity grid, e.g. 0 / 2.5 / 5 / 10 %), floored at a minimum tick, plus commission per
contract. Buying pays price * (1 + h); selling receives price * (1 - h).
"""

from __future__ import annotations

from dataclasses import dataclass

MULTIPLIER = 100.0


@dataclass(frozen=True)
class CostModel:
    haircut: float  # half-spread as a share of leg premium
    min_half_spread: float  # dollars per share, e.g. 0.01
    commission_per_contract: float  # dollars

    def half_spread(self, px: float) -> float:
        return max(self.haircut * px, self.min_half_spread)

    def fill(self, px: float, side: int) -> float:
        """side +1 buy, -1 sell. Never fills a sale below zero."""
        return max(px + side * self.half_spread(px), 0.0)


@dataclass(frozen=True)
class StraddleTrade:
    side: int  # +1 long, -1 short
    contracts: float
    entry_call: float
    entry_put: float
    exit_call: float
    exit_put: float


def straddle_pnl(t: StraddleTrade, cm: CostModel) -> tuple[float, float]:
    """(net P&L in dollars, net return on entry premium). Long buys both legs then sells them;
    short sells then buys back. Commission: 2 legs x 2 sides."""
    open_px = cm.fill(t.entry_call, t.side) + cm.fill(t.entry_put, t.side)
    close_px = cm.fill(t.exit_call, -t.side) + cm.fill(t.exit_put, -t.side)
    gross = t.side * (close_px - open_px) * MULTIPLIER * t.contracts
    commission = 4 * cm.commission_per_contract * t.contracts
    net = gross - commission
    premium = (t.entry_call + t.entry_put) * MULTIPLIER * t.contracts
    return net, net / premium if premium > 0 else float("nan")


def contracts_for_premium(budget: float, call: float, put: float) -> float:
    """Fixed-premium sizing (fractional contracts allowed for research scaling)."""
    prem = (call + put) * MULTIPLIER
    return budget / prem if prem > 0 else 0.0
