"""Pure option-chain math for one event: synchronous ATM pick, IV slice, skew, exit prices.

No IO. Inputs are 15-min bars keyed by bar start (naive ET). Prices are trade-based (closes):
Alpaca has no historical quotes, so 'synchronous' means call, put and stock all printed in the
same 15-min bar.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from tc.data.alpaca_options import OptBar
from tc.pricing import black76 as b
from tc.pricing.forward import parity_forward

BAR = timedelta(minutes=15)
EXPIRY_TIME = time(16, 0)
YEAR_DAYS = 365.0

Chain = dict[tuple[float, str], list[OptBar]]  # (strike, right) -> bars


def by_time(bars: list[OptBar]) -> dict[datetime, OptBar]:
    return {x.start_et: x for x in bars}


def in_window(bars: list[OptBar], day: date, start: time, end: time) -> list[OptBar]:
    a, z = datetime.combine(day, start), datetime.combine(day, end)
    return [x for x in bars if a <= x.start_et < z]


@dataclass(frozen=True)
class AtmQuote:
    bar_start: datetime
    strike: float
    call: float
    put: float
    spot: float
    call_volume: float
    put_volume: float
    call_trades: int
    put_trades: int

    @property
    def asof(self) -> datetime:
        return self.bar_start + BAR


def pick_atm(chain: Chain, stock: list[OptBar], day: date, start: time, end: time
             ) -> AtmQuote | None:
    """Nearest-to-spot strike whose call, put and the stock share a bar in the window; the
    latest such bar is used. Window volume/trades are per leg over the whole window."""
    st = by_time(in_window(stock, day, start, end))
    if not st:
        return None
    last_spot = st[max(st)].close
    best: AtmQuote | None = None
    for k in sorted({k for k, _ in chain}):
        c = in_window(chain.get((k, "call"), []), day, start, end)
        p = in_window(chain.get((k, "put"), []), day, start, end)
        common = sorted(set(by_time(c)) & set(by_time(p)) & set(st))
        if not common:
            continue
        t = common[-1]
        q = AtmQuote(t, k, by_time(c)[t].close, by_time(p)[t].close, st[t].close,
                     sum(x.volume for x in c), sum(x.volume for x in p),
                     sum(x.trades for x in c), sum(x.trades for x in p))
        if best is None or abs(k - last_spot) < abs(best.strike - last_spot):
            best = q
    return best


@dataclass(frozen=True)
class Slice:
    expiry: date
    t_years: float
    df: float
    forward: float
    iv: float  # from the ATM straddle
    straddle: float


def year_frac(asof: datetime, expiry: date) -> float:
    return (datetime.combine(expiry, EXPIRY_TIME) - asof).total_seconds() / (86400 * YEAR_DAYS)


def slice_iv(q: AtmQuote, expiry: date, rate: float) -> Slice:
    """Raises black76.IvError when the straddle is outside no-arbitrage bounds."""
    t = year_frac(q.asof, expiry)
    if t <= 0:
        raise b.IvError("expired at entry")
    df = math.exp(-rate * t)
    f = parity_forward(q.call, q.put, q.strike, df)
    if f <= 0:
        raise b.IvError("non-positive parity forward")
    straddle = q.call + q.put
    return Slice(expiry, t, df, f, b.straddle_implied_vol(straddle, f, q.strike, t, df), straddle)


def risk_reversal_25(chain: Chain, s: Slice, day: date, start: time, end: time,
                     asof: datetime) -> float | None:
    """IV(25d call) - IV(25d put) from OTM legs' last window prints, linear in delta.
    Legs whose last print is stale (more than 60 min before asof) are skipped."""
    pts: dict[str, list[tuple[float, float]]] = {"call": [], "put": []}
    for (k, right), bars in chain.items():
        if (right == "call") != (k > s.forward):
            continue  # OTM only
        w = in_window(bars, day, start, end)
        if not w or asof - (w[-1].start_et + BAR) > timedelta(minutes=60):
            continue
        t = s.t_years + (asof - (w[-1].start_et + BAR)).total_seconds() / (86400 * YEAR_DAYS)
        try:
            iv = b.implied_vol(right, w[-1].close, s.forward, k, t, s.df)
        except b.IvError:
            continue
        pts[right].append((abs(b.delta(right, s.forward, k, t, iv)), iv))
    ivs = []
    for right in ("call", "put"):
        xs = sorted(pts[right])
        lo = [p for p in xs if p[0] <= 0.25]
        hi = [p for p in xs if p[0] >= 0.25]
        if not lo or not hi:
            return None
        (d0, v0), (d1, v1) = lo[-1], hi[0]
        ivs.append(v0 if d1 == d0 else v0 + (0.25 - d0) * (v1 - v0) / (d1 - d0))
    return ivs[0] - ivs[1]


def last_in_window(bars: list[OptBar], day: date, start: time, end: time
                   ) -> tuple[float, datetime] | None:
    """Close and end time of the last bar in [start, end) on day."""
    w = in_window(bars, day, start, end)
    return (w[-1].close, w[-1].start_et + BAR) if w else None


def price_at(bars: list[OptBar], day: date, at: time, max_wait_bars: int
             ) -> tuple[float, datetime] | None:
    """Close of the bar starting at `at`, or of the first bar within max_wait_bars after it."""
    m = by_time(bars)
    t0 = datetime.combine(day, at)
    for i in range(max_wait_bars + 1):
        x = m.get(t0 + i * BAR)
        if x is not None:
            return x.close, x.start_et + BAR
    return None
