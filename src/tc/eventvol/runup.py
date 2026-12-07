"""Step C: pre-earnings implied-vol run-up (pre-registered, docs/event_vol_runup_prereg.md).

Long ATM straddle on the event expiry, bought N sessions before the last pre-release close and
sold at that close, optionally delta-hedged with stock at each session's close. Pure functions,
no IO. Prices are trade-based 15-min bar closes (Alpaca has no historical quotes).

Hedge model (stated in the pre-registration): Black-76 with a zero-rate forward equal to spot,
vol = that day's straddle-implied vol (or the last one available).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from tc.data.alpaca_options import OptBar
from tc.eventvol import chain as ch
from tc.eventvol.costs import MULTIPLIER, CostModel, StraddleTrade, straddle_pnl
from tc.pricing import black76 as b


@dataclass(frozen=True)
class Mark:
    """One session's close-window mark of the held straddle. Legs may be missing (no print)."""
    asof: datetime
    spot: float
    call: float | None
    put: float | None


def listed_expiry(expiries: list[date], bars_by_expiry: dict[date, list[OptBar]], day: date
                  ) -> date | None:
    """First expiry (ascending) with any print on `day`: listed and trading at entry."""
    for x in sorted(expiries):
        if any(bar.start_et.date() == day for bar in bars_by_expiry.get(x, [])):
            return x
    return None


def entry_quote(chain: ch.Chain, stock: list[OptBar], day: date, start: time, end: time,
                min_volume: float, min_trades: int) -> tuple[ch.AtmQuote | None, str | None]:
    """(quote, None) or (None, reason). Same synchronous ATM rule as Phase 1."""
    q = ch.pick_atm(chain, stock, day, start, end)
    if q is None:
        return None, "no_synchronous_atm_at_entry"
    if min(q.call_volume, q.put_volume) < min_volume or min(q.call_trades, q.put_trades) \
            < min_trades:
        return None, "illiquid_atm_at_entry"
    return q, None


def close_mark(call: list[OptBar], put: list[OptBar], stock: list[OptBar], day: date,
               start: time, end: time, max_stale_min: float) -> Mark | None:
    """Latest bar in the window where call, put and stock all printed; otherwise the latest
    stock bar with each leg's last window print if no more than max_stale_min older (a leg
    beyond that is None). None when the stock has no bar in the window."""
    st = ch.by_time(ch.in_window(stock, day, start, end))
    if not st:
        return None
    c = ch.by_time(ch.in_window(call, day, start, end))
    p = ch.by_time(ch.in_window(put, day, start, end))
    common = sorted(set(st) & set(c) & set(p))
    if common:
        t = common[-1]
        return Mark(t + ch.BAR, st[t].close, c[t].close, p[t].close)
    t = max(st)
    asof = t + ch.BAR

    def leg(m: dict[datetime, OptBar]) -> float | None:
        if not m:
            return None
        lt = max(m)
        return m[lt].close if asof - (lt + ch.BAR) <= timedelta(minutes=max_stale_min) else None

    return Mark(asof, st[t].close, leg(c), leg(p))


def straddle_iv(call: float, put: float, k: float, spot: float, expiry: date,
                asof: datetime) -> float | None:
    t = ch.year_frac(asof, expiry)
    if t <= 0:
        return None
    try:
        return b.straddle_implied_vol(call + put, spot, k, t, 1.0)
    except b.IvError:
        return None


def straddle_delta(k: float, spot: float, expiry: date, asof: datetime, iv: float) -> float:
    t = ch.year_frac(asof, expiry)
    return b.delta("call", spot, k, t, iv) + b.delta("put", spot, k, t, iv)


@dataclass(frozen=True)
class HedgeResult:
    pnl: float    # gross hedge P&L, dollars
    cost: float   # stock trading cost, dollars
    days: int     # rebalances


def hedge(marks: list[Mark], k: float, expiry: date, contracts: float, cost_bp: float
          ) -> HedgeResult | None:
    """Short delta x contracts x 100 shares from each mark to the next; unwound at the last
    mark. The first mark (entry) must give an IV; later marks without both legs reuse the last
    IV. Cost = cost_bp per side on traded notional, including the final unwind."""
    if len(marks) < 2:
        return None
    iv = None
    shares_prev = 0.0
    pnl = cost = 0.0
    for i, m in enumerate(marks[:-1]):
        if m.call is not None and m.put is not None:
            v = straddle_iv(m.call, m.put, k, m.spot, expiry, m.asof)
            iv = v if v is not None else iv
        if iv is None:
            return None
        shares = -straddle_delta(k, m.spot, expiry, m.asof, iv) * contracts * MULTIPLIER
        cost += abs(shares - shares_prev) * m.spot * cost_bp / 1e4
        pnl += shares * (marks[i + 1].spot - m.spot)
        shares_prev = shares
    cost += abs(shares_prev) * marks[-1].spot * cost_bp / 1e4
    return HedgeResult(pnl, cost, len(marks) - 1)


@dataclass(frozen=True)
class RunupLeg:
    """One event x entry offset N: the held straddle from entry to exit."""
    strike: float
    expiry: date
    marks: list[Mark]  # entry first, exit last; one per session

    @property
    def entry(self) -> Mark:
        return self.marks[0]

    @property
    def exit(self) -> Mark:
        return self.marks[-1]


@dataclass(frozen=True)
class RunupPnl:
    net: float
    ret: float
    option_net: float
    hedge_pnl: float
    hedge_cost: float


def trade_pnl(leg: RunupLeg, hedged: bool, cm: CostModel, premium: float, hedge_cost_bp: float
              ) -> RunupPnl | None:
    e, x = leg.entry, leg.exit
    if None in (e.call, e.put, x.call, x.put) or e.call + e.put <= 0:  # type: ignore[operator]
        return None
    contracts = premium / ((e.call + e.put) * MULTIPLIER)  # type: ignore[operator]
    opt, _ = straddle_pnl(StraddleTrade(1, contracts, e.call, e.put, x.call, x.put), cm)
    h = hedge(leg.marks, leg.strike, leg.expiry, contracts, hedge_cost_bp) if hedged else None
    if hedged and h is None:
        return None
    hp, hc = (h.pnl, h.cost) if h else (0.0, 0.0)
    net = opt + hp - hc
    return RunupPnl(net, net / premium, opt, hp, hc)


def split_in_window(marks: list[Mark], max_jump: float) -> bool:
    return any(abs(math.log(b2.spot / a.spot)) > max_jump for a, b2 in zip(marks, marks[1:],
                                                                         strict=False))
