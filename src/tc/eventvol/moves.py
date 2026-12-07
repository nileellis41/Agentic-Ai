"""Step A: forecast the earnings-move distribution from stock data only.

No options are needed, so the forecaster trains on 2017-2023 events and both 2024 and 2026 are
out of sample. Inputs are market data only (no fundamentals: user 2026-12-02, "don't add noise").
Every feature uses data up to the entry close (the session before the reaction); the target is
|log close(R) / close(E)|, the same close-to-close move the straddle panel realizes.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import date, datetime, time

from tc.data.alpaca_options import OptBar
from tc.eventvol.config import EventVolConfig
from tc.eventvol.panel import history_moves, last_before, realized_daily_var
from tc.eventvol.sessions import CLOSE, Placement, Sessions, dedupe_releases, place

FEATURES = (
    "hist_mean_4", "hist_mean_8", "hist_median_8", "hist_max_8", "hist_std_8", "hist_mean_12",
    "hist_n", "rv_20", "rv_60", "rv_ratio", "ret_5d_abs", "ret_20d", "dollar_vol_20_log",
    "vix", "vix_chg_5d", "is_bmo", "release_month", "days_since_last",
)


@dataclass(frozen=True)
class DailyBars:
    closes: dict[date, float]
    opens: dict[date, float]
    dollar_vol: dict[date, float]


def daily_bars(bars: list[OptBar]) -> DailyBars:
    return DailyBars({b.start_et.date(): b.close for b in bars},
                     {b.start_et.date(): b.open for b in bars},
                     {b.start_et.date(): b.close * b.volume for b in bars})


def _ret(closes: dict[date, float], a: date, b: date) -> float | None:
    if a in closes and b in closes and closes[a] > 0:
        return math.log(closes[b] / closes[a])
    return None


def _blocked(prior: list[Placement], s: Sessions, k: int) -> set[date]:
    out: set[date] = set()
    for q in prior:
        a = z = q.reaction
        out.add(a)
        for _ in range(k):
            a, z = s.prev_before(a), s.next_after(z)
            out |= {a, z}
    return out


def event_rows(symbol: str, sector: str, releases: list[datetime], db: DailyBars,
               vix: list[tuple[date, float]], ev: EventVolConfig, s: Sessions,
               holdout_year: int) -> list[dict]:
    daily = {d: (db.opens[d], c) for d, c in db.closes.items() if d in db.opens}
    placed = [place(t, s, daily, ev.timing.gap_ratio_min, ev.timing.min_abs_gap)
              for t in dedupe_releases(releases, ev.timing.amend_days, ev.timing.cluster_days)]
    rows = []
    for i, p in enumerate(placed):
        if p.reaction is None or p.entry is None:
            continue
        e, r = p.entry, p.reaction
        if holdout_year in (e.year, r.year):
            continue
        move = _ret(db.closes, e, r)
        if move is None:
            continue
        prior = [q for q in placed[:i] if q.reaction is not None and q.reaction < e]
        h4 = history_moves(prior, db.closes, 4)
        h8 = history_moves(prior, db.closes, 8)
        h12 = history_moves(prior, db.closes, 12)
        if len(h4) < ev.history.min_quarters:
            continue
        blocked = _blocked(prior, s, ev.diffusive.exclude_event_sessions)
        v20, n20 = realized_daily_var(db.closes, s, e, 20, blocked, 15)
        v60, n60 = realized_daily_var(db.closes, s, e, 60, blocked, ev.diffusive.min_obs)
        r5 = _ret(db.closes, s.back(e, 5), e)
        r20 = _ret(db.closes, s.back(e, 20), e)
        dv = [db.dollar_vol[d] for d in _last_sessions(s, e, 20) if d in db.dollar_vol]
        vx = last_before(vix, e)
        vx5 = last_before(vix, s.back(e, 5))
        last_r = max((q.reaction for q in prior), default=None)
        rows.append({
            "symbol": symbol, "sector": sector, "entry_date": e, "reaction_date": r,
            "entry_ts": datetime.combine(e, CLOSE), "year": e.year, "timing": p.timing_final,
            "move": move, "abs_move": abs(move),
            "hist_mean_4": statistics.fmean(h4), "hist_mean_8": statistics.fmean(h8),
            "hist_median_8": statistics.median(h8), "hist_max_8": max(h8),
            "hist_std_8": statistics.stdev(h8) if len(h8) > 1 else None,
            "hist_mean_12": statistics.fmean(h12), "hist_n": len(h12),
            "rv_20": math.sqrt(v20) if v20 is not None else None,
            "rv_60": math.sqrt(v60) if v60 is not None else None,
            "rv_ratio": math.sqrt(v20 / v60) if v20 and v60 else None,
            "ret_5d_abs": abs(r5) if r5 is not None else None, "ret_20d": r20,
            "dollar_vol_20_log": math.log(statistics.fmean(dv)) if len(dv) >= 10 else None,
            "vix": vx[1] if vx else None,
            "vix_chg_5d": (vx[1] - vx5[1]) if vx and vx5 else None,
            "is_bmo": 1.0 if p.timing_final == "bmo" else 0.0,
            "release_month": float(r.month),
            "days_since_last": float((e - last_r).days) if last_r else None,
            # point-in-time stamps for the look-ahead guard
            "hist_asof": datetime.combine(max(q.reaction for q in prior), CLOSE),
            "vix_asof": datetime.combine(vx[0], time(23, 59)) if vx else None,
            "rv_asof": datetime.combine(e, CLOSE),
        })
    return rows


def _last_sessions(s: Sessions, end: date, n: int) -> list[date]:
    out, d = [end], end
    for _ in range(n - 1):
        d = s.prev_before(d)
        out.append(d)
    return out
