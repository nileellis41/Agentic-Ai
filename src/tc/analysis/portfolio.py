"""Confident-only event portfolio vs an equal-weight basket of the same companies.

A trade enters at the decision-day open (the overnight gap is not tradable) and exits at the
close `hold` trading days later: day 0 earns open -> close, each later day close -> close.
Open positions share capital equally; with none open the portfolio holds cash (0%).
Costs are charged one way on the entry day and one way on the exit day, scaled by the
position's weight. Positions are cut at `last_day`, so nothing reads into the holdout.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from math import sqrt

from tc.analysis.event_windows import Series

TRADING_DAYS = 252


@dataclass(frozen=True)
class Trade:
    symbol: str
    decision_day: date
    side: int  # +1 long, -1 short


def trade_path(stock: Series, trade: Trade, hold: int, last_day: date) -> list[tuple[date, float]]:
    """Daily returns of one trade, signed by side. Empty if the decision day has no bar."""
    i = stock.index(trade.decision_day)
    if i is None:
        return []
    out = []
    for k in range(hold + 1):
        j = i + k
        if j >= len(stock.dates) or stock.dates[j] > last_day:
            break
        start = stock.open[j] if k == 0 else stock.close[j - 1]
        end = stock.close[j]
        if start is None or end is None or start == 0:
            break
        out.append((stock.dates[j], trade.side * (end / start - 1.0)))
    return out


def portfolio_returns(
    paths: list[list[tuple[date, float]]], days: list[date], cost_one_way: float
) -> dict[date, float]:
    """Equal weight across positions open that day; cash (0) when none."""
    by_day: dict[date, list[tuple[float, bool, bool]]] = defaultdict(list)
    for path in paths:
        for k, (d, r) in enumerate(path):
            by_day[d].append((r, k == 0, k == len(path) - 1))
    out = {}
    for d in days:
        legs = by_day.get(d, [])
        if not legs:
            out[d] = 0.0
            continue
        w = 1.0 / len(legs)
        out[d] = sum(w * (r - cost_one_way * (first + last)) for r, first, last in legs)
    return out


def basket_returns(series: dict[str, Series], days: list[date]) -> dict[date, float]:
    """Equal-weight daily close-to-close return of every symbol with both closes."""
    out = {}
    for d in days:
        rets = []
        for s in series.values():
            i = s.index(d)
            if i is None or i == 0:
                continue
            a, b = s.close[i - 1], s.close[i]
            if a and b is not None:
                rets.append(b / a - 1.0)
        out[d] = sum(rets) / len(rets) if rets else 0.0
    return out


@dataclass(frozen=True)
class Perf:
    total: float
    ann_return: float
    ann_vol: float
    sharpe: float | None
    max_drawdown: float
    invested_share: float


def performance(daily: dict[date, float]) -> Perf:
    rets = [daily[d] for d in sorted(daily)]
    n = len(rets)
    if n == 0:
        raise ValueError("no days")
    value, peak, mdd = 1.0, 1.0, 0.0
    for r in rets:
        value *= 1 + r
        peak = max(peak, value)
        mdd = min(mdd, value / peak - 1)
    mean = sum(rets) / n
    sd = sqrt(sum((r - mean) ** 2 for r in rets) / (n - 1)) if n > 1 else 0.0
    return Perf(
        total=value - 1, ann_return=value ** (TRADING_DAYS / n) - 1,
        ann_vol=sd * sqrt(TRADING_DAYS),
        sharpe=None if sd == 0 else mean / sd * sqrt(TRADING_DAYS),
        max_drawdown=mdd, invested_share=sum(r != 0 for r in rets) / n,
    )
