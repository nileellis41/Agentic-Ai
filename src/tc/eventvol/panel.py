"""Phase 1 event panel: one row per earnings release with the implied and realized move.

Every row carries `exclude_reason` (null = usable) so the data-quality report can count each
exclusion. Feature timestamps are stored in *_asof columns and checked against entry_ts by
`assert_point_in_time` (rule 1).
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from tc.data.alpaca_options import AlpacaOptionsClient, Contract, OptBar
from tc.eventvol import chain as ch
from tc.eventvol.config import EventVolConfig
from tc.eventvol.sessions import CLOSE, Placement, Sessions, dedupe_releases, place
from tc.pricing import black76 as b
from tc.pricing import event_variance as evar
from tc.pricing.forward import continuous_rate, interp_rate

ASOF_COLUMNS = ("atm_asof", "t3_asof", "rv_asof", "hist_asof", "vix_asof", "rate_asof",
                "shares_asof")


@dataclass(frozen=True)
class MarketData:
    """Daily inputs shared across symbols. Each FRED series: sorted (date, value)."""
    vix: list[tuple[date, float]]
    r1m: list[tuple[date, float]]
    r3m: list[tuple[date, float]]


def last_before(series: list[tuple[date, float]], d: date) -> tuple[date, float] | None:
    """Latest observation dated strictly before d (FRED values publish after the 16:00 entry)."""
    out = None
    for x in series:
        if x[0] < d:
            out = x
        else:
            break
    return out


def daily_map(bars: list[OptBar]) -> dict[date, tuple[float, float]]:
    return {x.start_et.date(): (x.open, x.close) for x in bars}


def realized_daily_var(closes: dict[date, float], s: Sessions, entry: date, window: int,
                       blocked: set[date], min_obs: int) -> tuple[float | None, int]:
    """Mean squared log return over the `window` sessions ending at entry, skipping returns
    that end on a blocked session (earlier releases +/- k) or that span missing days."""
    rets = []
    d = entry
    for _ in range(window):
        p = s.prev_before(d)
        if d not in blocked and d in closes and p in closes and closes[p] > 0:
            rets.append(math.log(closes[d] / closes[p]))
        d = p
    if len(rets) < min_obs:
        return None, len(rets)
    return sum(r * r for r in rets) / len(rets), len(rets)


def history_moves(prior: list[Placement], closes: dict[date, float], n: int) -> list[float]:
    """|log close(R)/close(E)| for the last n prior releases with both closes present."""
    out = []
    for p in reversed(prior):
        if p.reaction in closes and p.entry in closes:
            out.append(abs(math.log(closes[p.reaction] / closes[p.entry])))
        if len(out) == n:
            break
    return out


def expiries_after(contracts: list[Contract]) -> list[date]:
    return sorted({c.expiry for c in contracts})


def build_chain(contracts: list[Contract], expiry: date,
                bars: dict[str, list[OptBar]]) -> ch.Chain:
    return {(c.strike, c.right): bars.get(c.symbol, []) for c in contracts if c.expiry == expiry}


@dataclass
class SymbolInputs:
    symbol: str
    sector: str
    releases: list[datetime]  # EDGAR item 2.02 acceptance times (all years)
    daily: list[OptBar]  # split-adjusted 1Day bars, 2016-2024 and 2026
    shares: list[tuple[date, float]]  # (filed, shares), sorted
    ex_dates: list[date]


def build_symbol(inp: SymbolInputs, ev: EventVolConfig, s: Sessions, mkt: MarketData,
                 api: AlpacaOptionsClient, holdout_year: int,
                 log: Callable[[str], None] = print) -> list[dict]:
    daily = daily_map(inp.daily)
    closes = {d: v[1] for d, v in daily.items()}
    placed = [(t, place(t, s, daily, ev.timing.gap_ratio_min,
                         ev.timing.min_abs_gap))
              for t in dedupe_releases(inp.releases, ev.timing.amend_days,
                                             ev.timing.cluster_days)]
    rows = []
    for i, (ts, p) in enumerate(placed):
        if not (ev.sample.start <= ts.date() <= ev.sample.end):
            continue
        prior = [q for _, q in placed[:i] if q.reaction is not None]
        row = _event_row(inp, ts, p, prior, closes, ev, s, mkt, api, holdout_year)
        rows.append(row)
    log(f"{inp.symbol}: {len(rows)} events, "
        f"{sum(r['exclude_reason'] is None for r in rows)} usable")
    return rows


def _event_row(inp: SymbolInputs, ts: datetime, p: Placement, prior: list[Placement],
               closes: dict[date, float], ev: EventVolConfig, s: Sessions, mkt: MarketData,
               api: AlpacaOptionsClient, holdout_year: int) -> dict:
    row: dict = {"symbol": inp.symbol, "sector": inp.sector, "release_ts": ts,
                 "timing_edgar": p.timing_edgar, "timing": p.timing_final,
                 "timing_flag": p.flag, "gap_bmo": p.gap_bmo, "gap_amc": p.gap_amc,
                 "exclude_reason": None}

    def out(reason: str) -> dict:
        row["exclude_reason"] = reason
        return row

    if p.reaction is None or p.entry is None:
        return out("timing_ambiguous")
    e, r = p.entry, p.reaction
    row.update(entry_date=e, reaction_date=r, entry_ts=datetime.combine(e, CLOSE),
               year=e.year)
    if holdout_year in (e.year, r.year):
        return out("holdout")
    if e < ev.sample.options_data_start:
        return out("before_options_data")

    # --- features that need no options (point in time: everything strictly before entry) ---
    blocked = {d for q in prior for d in _around(q.reaction, ev.diffusive.exclude_event_sessions,
                                                 s)}
    dvar, n_rv = realized_daily_var(closes, s, e, ev.diffusive.rv_window_sessions, blocked,
                                    ev.diffusive.min_obs)
    row.update(rv_daily_var=dvar, rv_obs=n_rv, rv_asof=datetime.combine(e, CLOSE))
    h_short = history_moves([q for q in prior if q.reaction < e], closes,
                            ev.history.quarters_short)
    h_long = history_moves([q for q in prior if q.reaction < e], closes, ev.history.quarters_long)
    ok_hist = len(h_short) >= ev.history.min_quarters
    row.update(hist_n=len(h_long),
               hist_mean_8=statistics.fmean(h_short) if ok_hist else None,
               hist_median_8=statistics.median(h_short) if ok_hist else None,
               hist_mean_12=statistics.fmean(h_long) if ok_hist else None,
               hist_median_12=statistics.median(h_long) if ok_hist else None,
               hist_asof=(datetime.combine(max(q.reaction for q in prior if q.reaction < e),
                                           CLOSE) if any(q.reaction < e for q in prior)
                          else None),
               days_since_last=((e - max(q.reaction for q in prior if q.reaction < e)).days
                                if any(q.reaction < e for q in prior) else None))
    vix = last_before(mkt.vix, e)
    vix5 = last_before(mkt.vix, s.back(e, 5))
    row.update(vix=vix[1] if vix else None,
               vix_chg_5d=(vix[1] - vix5[1]) if vix and vix5 else None,
               vix_asof=datetime.combine(vix[0], time(23, 59)) if vix else None)
    sh = [x for x in inp.shares if x[0] < e]
    row.update(shares=sh[-1][1] if sh else None,
               shares_asof=datetime.combine(sh[-1][0], time(0, 0)) if sh else None)

    # --- options ---
    spot0 = closes.get(e)
    if spot0 is None:
        return out("no_daily_close_at_entry")
    win_start = datetime.combine(e, ev.entry.window_start)
    win_end = datetime.combine(r, CLOSE)
    stock = api.stock_bars(inp.symbol, win_start, win_end)
    raw_e = [x.close for x in stock if x.start_et.date() == e]
    # Daily closes are split-adjusted; strikes are not. Before a later split (NVDA 2024-06,
    # WMT 2024-02) re-centre the strike band on the raw intraday price.
    split_adjusted = bool(raw_e) and abs(raw_e[-1] / spot0 - 1) > 0.2
    row["band_from_raw_price"] = split_adjusted
    if split_adjusted:
        spot0 = raw_e[-1]
    band = ev.strikes.band_pct
    contracts = api.contracts(inp.symbol, s.next_after(e),
                              e + timedelta(days=ev.strikes.max_expiry_days),
                              spot0 * (1 - band), spot0 * (1 + band))
    exps = [x for x in expiries_after(contracts) if x >= r]
    if not exps:
        return out("no_expiry_after_event")
    t2 = exps[0]
    n2 = s.count_between(e, t2) - 1  # sessions to T2, event session excluded
    t3 = next((x for x in exps[1:]
               if s.count_between(e, x) - 1 - n2 >= ev.strikes.min_t3_gap_sessions), None)
    row.update(t2_expiry=t2, t3_expiry=t3, n2=n2,
               n3=(s.count_between(e, t3) - 1) if t3 else None,
               ex_div_in_window=any(e < d <= t2 for d in inp.ex_dates))
    syms = [c.symbol for c in contracts if c.expiry in (t2, t3)]
    bars = api.option_bars(syms, win_start, win_end)
    spy =api.stock_bars(ev.sample.market_underlying, win_start, win_end)
    c2 = build_chain(contracts, t2, bars)
    q2 = ch.pick_atm(c2, stock, e, ev.entry.window_start, ev.entry.window_end)
    if q2 is None:
        return out("no_synchronous_atm_bar")
    row.update(atm_strike=q2.strike, atm_bar=q2.bar_start, atm_asof=q2.asof, spot=q2.spot,
               call_entry=q2.call, put_entry=q2.put, atm_dist=abs(q2.strike / q2.spot - 1),
               call_volume=q2.call_volume, put_volume=q2.put_volume,
               call_trades=q2.call_trades, put_trades=q2.put_trades,
               market_cap=(row["shares"] * q2.spot) if row["shares"] else None)
    liq = ev.liquidity
    if min(q2.call_volume, q2.put_volume) < liq.min_leg_volume or \
            min(q2.call_trades, q2.put_trades) < liq.min_leg_trades:
        return out("illiquid_atm")
    r1, r3 = last_before(mkt.r1m, e), last_before(mkt.r3m, e)
    if r1 is None or r3 is None:
        return out("no_rate")
    days2 = ch.year_frac(q2.asof, t2) * 365
    rate = interp_rate(days2, continuous_rate(r1[1]), continuous_rate(r3[1]))
    row.update(rate=rate, rate_asof=datetime.combine(min(r1[0], r3[0]), time(23, 59)))
    try:
        sl2 = ch.slice_iv(q2, t2, rate)
    except b.IvError as exc:
        return out(f"iv_fail_t2:{exc}")
    row.update(t2_years=sl2.t_years, forward=sl2.forward, iv_t2=sl2.iv,
               implied_move_straddle=sl2.straddle / q2.spot,
               deep_itm_flag=row["atm_dist"] > 0.05)
    row["rr25"] = ch.risk_reversal_25(c2, sl2, e, ev.entry.window_start, ev.entry.window_end,
                                      q2.asof)

    # T3 slice and the event variance
    iv3 = None
    if t3 is not None:
        q3 = ch.pick_atm(build_chain(contracts, t3, bars), stock, e, ev.entry.window_start,
                         ev.entry.window_end)
        if q3 is not None:
            try:
                iv3 = ch.slice_iv(q3, t3, rate).iv
                t3y = ch.year_frac(q3.asof, t3)
                row.update(iv_t3=iv3, t3_years=t3y, t3_asof=q3.asof)
            except b.IvError:
                iv3 = None
    row["term_slope"] = (iv3 - sl2.iv) if iv3 is not None else None
    ev_two = (evar.two_expiry(sl2.iv, sl2.t_years, n2, iv3, row["t3_years"], row["n3"])
              if iv3 is not None else None)
    ev_rv = evar.realized(sl2.iv, sl2.t_years, n2, dvar) if dvar is not None else None
    # Primary: realized diffusive vol (spec); two-expiry as the fallback and a cross-check.
    primary = ev_rv or ev_two
    row.update(
        event_vol_rv=ev_rv.jump_vol if ev_rv else None,
        event_vol_two_expiry=ev_two.jump_vol if ev_two else None,
        event_method=primary.method if primary else "straddle_only",
        event_var_clipped=primary.clipped if primary else None,
        implied_move_event=primary.implied_abs_move if primary else None,
    )
    row["implied_move"] = (row["implied_move_event"]
                           if primary and not primary.clipped else row["implied_move_straddle"])
    row["implied_move_source"] = ("event" if primary and not primary.clipped else "straddle")

    # --- outcomes (after entry; never features) ---
    for tag, at in (("open15", ev.exit.open_bar), ("close", ev.exit.close_bar)):
        px = ch.price_at(stock, r, at, ev.exit.max_wait_bars)
        cpx = ch.price_at(c2.get((q2.strike, "call"), []), r, at, ev.exit.max_wait_bars)
        ppx = ch.price_at(c2.get((q2.strike, "put"), []), r, at, ev.exit.max_wait_bars)
        spx = ch.price_at(spy, r, at, ev.exit.max_wait_bars)
        spy_e = ch.price_at(spy, e, q2.bar_start.time(), 0)
        row[f"realized_{tag}"] = abs(math.log(px[0] / q2.spot)) if px else None
        row[f"ret_{tag}"] = math.log(px[0] / q2.spot) if px else None
        row[f"spy_ret_{tag}"] = (math.log(spx[0] / spy_e[0]) if spx and spy_e else None)
        row[f"call_exit_{tag}"] = cpx[0] if cpx else None
        row[f"put_exit_{tag}"] = ppx[0] if ppx else None
        row[f"exit_method_{tag}"] = "bar"
    # Close exit: T2 expiring on the reaction day settles at intrinsic (the contract payoff);
    # otherwise each leg's last print in the final window, with its staleness recorded.
    px_close = ch.price_at(stock, r, ev.exit.close_bar, ev.exit.max_wait_bars)
    if px_close is not None:
        k, s_close = q2.strike, px_close[0]
        if t2 == r:
            row.update(call_exit_close=max(s_close - k, 0.0), put_exit_close=max(k - s_close, 0.0),
                       exit_method_close="expiry_intrinsic", exit_stale_min_close=0.0)
        else:
            lc = ch.last_in_window(c2.get((k, "call"), []), r, ev.exit.close_window_start, CLOSE)
            lp = ch.last_in_window(c2.get((k, "put"), []), r, ev.exit.close_window_start, CLOSE)
            row.update(call_exit_close=lc[0] if lc else None, put_exit_close=lp[0] if lp else None,
                       exit_method_close="last_trade",
                       exit_stale_min_close=(max((px_close[1] - x[1]).total_seconds() / 60
                                                 for x in (lc, lp)) if lc and lp else None))
    if row["realized_close"] is None:
        return out("no_exit_price")
    im = row["implied_move"]
    for tag in ("open15", "close"):
        rv = row[f"realized_{tag}"]
        row[f"ratio_{tag}"] = rv / im if rv is not None and im else None
        row[f"exceed_{tag}"] = (rv > im) if rv is not None and im else None
    row["_chain"] = chain_snapshot(inp.symbol, e, r, contracts, bars, stock, q2, px_close[0],
                                   [x for x in (t2, t3) if x is not None], ev)
    return row


def chain_snapshot(symbol: str, e: date, r: date, contracts: list[Contract],
                   bars: dict[str, list[OptBar]], stock: list[OptBar], q2: ch.AtmQuote,
                   stock_close_r: float, expiries: list[date], ev: EventVolConfig) -> list[dict]:
    """Every band strike of T2/T3: entry = last print in the entry window (staleness vs the ATM
    bar), exits at open+15 and at the close (intrinsic when the contract expires on R)."""
    out = []
    for c in contracts:
        if c.expiry not in expiries:
            continue
        b = bars.get(c.symbol, [])
        w = ch.in_window(b, e, ev.entry.window_start, ev.entry.window_end)
        last = ch.last_in_window(b, e, ev.entry.window_start, ev.entry.window_end)
        o15 = ch.price_at(b, r, ev.exit.open_bar, ev.exit.max_wait_bars)
        if c.expiry == r:
            intrinsic = (max(stock_close_r - c.strike, 0.0) if c.right == "call"
                         else max(c.strike - stock_close_r, 0.0))
            close_px, close_m = intrinsic, "expiry_intrinsic"
        else:
            lc = ch.last_in_window(b, r, ev.exit.close_window_start, CLOSE)
            close_px, close_m = (lc[0], "last_trade") if lc else (None, None)
        out.append({
            "symbol": symbol, "entry_date": e, "expiry": c.expiry,
            "tenor": "T2" if c.expiry == expiries[0] else "T3", "strike": c.strike,
            "right": c.right, "entry_px": last[0] if last else None,
            "entry_stale_min": ((q2.asof - last[1]).total_seconds() / 60) if last else None,
            "entry_volume": float(sum(x.volume for x in w)),
            "entry_trades": sum(x.trades for x in w),
            "exit_open15": o15[0] if o15 else None, "exit_close": close_px,
            "exit_close_method": close_m,
        })
    return out


def _around(d: date, k: int, s: Sessions) -> list[date]:
    out = [d]
    a = z = d
    for _ in range(k):
        a, z = s.prev_before(a), s.next_after(z)
        out += [a, z]
    return out


class LookAheadError(AssertionError):
    pass


def assert_point_in_time(rows: list[dict]) -> int:
    """Every *_asof present must be <= entry_ts. Returns the number of checked values."""
    n = 0
    for row in rows:
        et = row.get("entry_ts")
        if et is None:
            continue
        for col in ASOF_COLUMNS:
            v = row.get(col)
            if v is None:
                continue
            n += 1
            if v > et:
                raise LookAheadError(f"{row['symbol']} {row['release_ts']}: {col}={v} > {et}")
    return n
