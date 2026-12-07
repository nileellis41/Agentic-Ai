"""Trade optimization arm: entry, exit and sizing rules applied to a signal's calls.

Every rule takes the same calls (symbol, decision day, side, conviction, vol) and changes one
thing against the baseline (enter at the day-0 open, exit at the day-1 close). Prices are
split- and dividend-adjusted daily bars; an intraday entry price from raw minute bars is put on
the same basis with that day's adjusted/raw close ratio.

A trade's path is one return per trading day it is open: the first leg runs from the entry
price to that day's close (or to the exit price), later legs close to close. Returns are signed
by side. Parameters come from config `trade_opt`, set before any result; nothing is fit here.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date
from math import sqrt

TRADING_DAYS = 252


@dataclass(frozen=True)
class Bars:
    """One symbol's adjusted daily bars, sorted by date."""

    dates: list[date]
    open: list[float]
    high: list[float]
    low: list[float]
    close: list[float]

    def index(self, day: date) -> int | None:
        i = bisect_left(self.dates, day)
        return i if i < len(self.dates) and self.dates[i] == day else None


@dataclass(frozen=True)
class Call:
    symbol: str
    decision_day: date
    side: int  # +1 long, -1 short
    daily_vol: float  # annualized ewma vol / sqrt(252)
    conviction: float = 1.0  # |score| * confidence for the agent; 1 when the signal has none
    gap_xs: float | None = None  # prior close -> day-0 open, minus SPY


@dataclass(frozen=True)
class Entry:
    """Where a trade starts: at day `i`'s open, its close, or a given adjusted price whose
    first leg ends at day `i`'s close (an extended-hours or intraday fill)."""

    i: int
    kind: str  # "open" | "close" | "price"
    price: float | None = None


@dataclass
class Trade:
    call: Call
    legs: list[tuple[date, float]]  # signed returns
    notional: float = 1.0
    extra_entry_cost: float = 0.0  # one way, on top of the base cost
    hedge_legs: list[tuple[date, float]] = field(default_factory=list)  # signed SPY offsets

    @property
    def gross(self) -> float:
        v = 1.0
        for _, r in self.legs:
            v *= 1 + r
        return v - 1


def daily_vol(annualized: float) -> float:
    return annualized / sqrt(TRADING_DAYS)


def entry_price(bars: Bars, e: Entry) -> float:
    if e.kind == "open":
        return bars.open[e.i]
    if e.kind == "close":
        return bars.close[e.i]
    assert e.price is not None
    return e.price


def first_leg_day(e: Entry) -> int:
    """Index of the first day whose close marks the trade: the next day for a close entry."""
    return e.i + 1 if e.kind == "close" else e.i


# ---------- exits: each returns the exit (day index, adjusted price) ----------

def exit_fixed(bars: Bars, e: Entry, hold: int, last: int) -> tuple[int, float] | None:
    """Close of day e.i + hold (hold counts from the decision day), cut at `last`."""
    j = min(e.i + hold, last)
    if j < first_leg_day(e):
        return None
    return j, bars.close[j]


def exit_stops(bars: Bars, e: Entry, side: int, dvol: float, stop_sigma: float,
               target_sigma: float, hold: int, last: int) -> tuple[int, float] | None:
    """Stop-loss and take-profit at fixed distances from the entry price, in daily vols.
    A gap through a level fills at the open; if both levels are touched in one day the stop
    is assumed first (conservative). Otherwise exit at the close of day e.i + hold."""
    p0 = entry_price(bars, e)
    stop = p0 * (1 - side * stop_sigma * dvol)
    target = p0 * (1 + side * target_sigma * dvol)
    end = min(e.i + hold, last)
    for j in range(first_leg_day(e), end + 1):
        o, hi, lo = bars.open[j], bars.high[j], bars.low[j]
        if not (e.kind == "open" and j == e.i):  # an open entry has no gap on its first day
            if side * (o - stop) <= 0:
                return j, o
            if side * (o - target) >= 0:
                return j, o
        hit_stop = lo <= stop if side > 0 else hi >= stop
        hit_target = hi >= target if side > 0 else lo <= target
        if hit_stop:
            return j, stop
        if hit_target:
            return j, target
    return (end, bars.close[end]) if end >= first_leg_day(e) else None


def exit_trailing(bars: Bars, e: Entry, side: int, dvol: float, trail_sigma: float,
                  hold: int, last: int) -> tuple[int, float] | None:
    """Trailing stop `trail_sigma` daily vols behind the best close since entry (entry price
    counts as the first best). Gap through the level fills at the open."""
    best = entry_price(bars, e)
    end = min(e.i + hold, last)
    for j in range(first_leg_day(e), end + 1):
        level = best * (1 - side * trail_sigma * dvol)
        o, hi, lo = bars.open[j], bars.high[j], bars.low[j]
        if not (e.kind == "open" and j == e.i) and side * (o - level) <= 0:
            return j, o
        if (lo <= level) if side > 0 else (hi >= level):
            return j, level
        c = bars.close[j]
        best = max(best, c) if side > 0 else min(best, c)
    return (end, bars.close[end]) if end >= first_leg_day(e) else None


def exit_fade(bars: Bars, e: Entry, side: int, check_day: int, hold: int,
              last: int) -> tuple[int, float] | None:
    """Exit at the close of day e.i + check_day unless the trade is up by then; then hold to
    the close of day e.i + hold."""
    j = min(e.i + check_day, last)
    if j < first_leg_day(e):
        return None
    if side * (bars.close[j] / entry_price(bars, e) - 1) <= 0:
        return j, bars.close[j]
    return exit_fixed(bars, e, hold, last)


# ---------- paths ----------

def legs(bars: Bars, e: Entry, side: int, exit_: tuple[int, float]) -> list[tuple[date, float]]:
    j_exit, p_exit = exit_
    out, mark = [], entry_price(bars, e)
    for j in range(first_leg_day(e), j_exit + 1):
        end = p_exit if j == j_exit else bars.close[j]
        out.append((bars.dates[j], side * (end / mark - 1)))
        mark = bars.close[j]
    return out


def spy_offsets(spy: Bars, stock_legs: list[tuple[date, float]], e: Entry,
                side: int) -> list[tuple[date, float]] | None:
    """The SPY return over each leg's dates, signed against the position (the hedge). Open
    and close entries only; None if SPY lacks a bar."""
    out = []
    for k, (d, _) in enumerate(stock_legs):
        j = spy.index(d)
        from_open = k == 0 and e.kind == "open"
        if j is None or (j == 0 and not from_open):
            return None
        start = spy.open[j] if from_open else spy.close[j - 1]
        out.append((d, -side * (spy.close[j] / start - 1)))
    return out


def make_trade(call: Call, bars: Bars, e: Entry, exit_: tuple[int, float] | None, *,
               notional: float = 1.0, extra_entry_cost: float = 0.0,
               spy: Bars | None = None) -> Trade | None:
    if exit_ is None:
        return None
    path = legs(bars, e, call.side, exit_)
    if not path:
        return None
    hedge: list[tuple[date, float]] = []
    if spy is not None:
        h = spy_offsets(spy, path, e, call.side)
        if h is None:
            return None
        hedge = h
    return Trade(call, path, notional, extra_entry_cost, hedge)


def size_notional(call: Call, target_daily_vol: float, ref_conviction: float) -> float:
    """S1: scale to a target daily vol and by conviction relative to the confident floor;
    capped at 1 (no leverage)."""
    if call.daily_vol <= 0:
        return 0.0
    return min(1.0, target_daily_vol / call.daily_vol * call.conviction / ref_conviction)


def underreacted(call: Call, max_z: float) -> bool:
    """E2: the gap moved less than `max_z` daily vols in the call's direction (or against it)."""
    if call.gap_xs is None or call.daily_vol <= 0:
        return False
    return call.side * call.gap_xs / call.daily_vol < max_z


def gap_agrees(call: Call) -> bool:
    """E1: the overnight gap (vs SPY) points the same way as the call."""
    return call.gap_xs is not None and call.gap_xs != 0 and (call.gap_xs > 0) == (call.side > 0)


# ---------- book ----------

def daily_book(trades: list[Trade], days: list[date], cost_one_way: float,
               hedge_cost_one_way: float = 0.0) -> dict[date, float]:
    """Capital split across open positions by notional, no leverage: the day's return is
    sum(notional * net leg) / max(1, sum(notional)). Cash (0) when nothing is open."""
    by_day: dict[date, list[tuple[float, float]]] = defaultdict(list)
    for t in trades:
        n = len(t.legs)
        hedge = dict(t.hedge_legs)
        for k, (d, r) in enumerate(t.legs):
            c = 0.0
            if k == 0:
                c += cost_one_way + t.extra_entry_cost
            if k == n - 1:
                c += cost_one_way
            if t.hedge_legs:
                r += hedge[d]
                c += hedge_cost_one_way * ((k == 0) + (k == n - 1))
            by_day[d].append((t.notional, r - c))
    out = {}
    for d in days:
        legs_ = by_day.get(d, [])
        total = sum(n for n, _ in legs_)
        out[d] = sum(n * x for n, x in legs_) / max(1.0, total) if legs_ else 0.0
    return out


def trade_net(t: Trade, cost_one_way: float, hedge_cost_one_way: float = 0.0) -> float:
    """Compounded net return of one trade at full notional, hedge included."""
    hedge = dict(t.hedge_legs)
    v = 1.0
    for d, r in t.legs:
        v *= 1 + r + hedge.get(d, 0.0)
    cost = 2 * cost_one_way + t.extra_entry_cost
    if t.hedge_legs:
        cost += 2 * hedge_cost_one_way
    return v - 1 - cost


def with_notional(t: Trade, n: float) -> Trade:
    return replace(t, notional=n)
