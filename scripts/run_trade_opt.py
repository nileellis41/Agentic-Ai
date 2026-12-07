"""Trade optimization arm: each entry, exit and sizing rule on its own vs one baseline.

    uv run --env-file .env python scripts/run_trade_opt.py

Signals: the LLM agent's saved 2024 calls (confident book, and every event), and quant v4's
confident tails on 2016-19 and 2020-24 as a no-LLM check of each rule on a larger sample.
After-hours and delayed-open entries use Alpaca SIP 1-minute bars (agent events only). Rule
settings: config `trade_opt`, set before results. No LLM calls. Writes reports/trade_opt.md and
reports/trade_opt_trades.csv. Nothing reads 2025.
"""

from __future__ import annotations

import argparse
import csv
import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from math import sqrt
from pathlib import Path

import polars as pl

from tc.analysis.day1 import agent_scores
from tc.analysis.portfolio import performance
from tc.analysis.trade_opt import (
    Bars,
    Call,
    Entry,
    Trade,
    daily_book,
    daily_vol,
    exit_fade,
    exit_fixed,
    exit_stops,
    exit_trailing,
    gap_agrees,
    make_trade,
    size_notional,
    trade_net,
    underreacted,
    with_notional,
)
from tc.backtest.quant_v2 import load_features
from tc.backtest.quant_v4 import quant_v4_signal, v3_inputs
from tc.config import Config, startup
from tc.control.pipeline import load_events
from tc.data.alpaca import AlpacaClient, Bar
from tc.data.cache import DiskCache
from tc.data.store import read_dataset
from tc.events.build import in_window

OPEN = time(9, 30)


def to_bars(df: pl.DataFrame) -> Bars:
    df = df.drop_nulls(["open", "high", "low", "close"]).sort("date")
    return Bars(df["date"].to_list(), df["open"].to_list(), df["high"].to_list(),
                df["low"].to_list(), df["close"].to_list())


def gap_xs(b: Bars, spy: Bars, day: date) -> float | None:
    i, k = b.index(day), spy.index(day)
    if not i or not k:
        return None
    return (b.open[i] / b.close[i - 1] - 1) - (spy.open[k] / spy.close[k - 1] - 1)


@dataclass
class Intraday:
    """Adjusted entry prices from minute bars, by accession and rule key."""

    prices: dict[str, dict[str, tuple[float, datetime]]]
    open_check: list[float]  # |SIP 9:30 bar open / unadjusted daily open - 1|
    # (timing, share of the prior close -> day-0 open move already done at the first bar
    # at or after EDGAR acceptance); events with a gap of at least 1% only
    priced: list[tuple[str, float]]


def last_index(b: Bars, end: date) -> int:
    i = len(b.dates) - 1
    while i >= 0 and b.dates[i] > end:
        i -= 1
    return i


# ---------- rules ----------

Rule = Callable[[Call, Bars, Bars, int], Trade | None]


def rules(cfg: Config, intraday: Intraday | None, acc_of: dict[int, str]) -> dict[str, Rule]:
    t = cfg.trade_opt
    h1, h20 = t.baseline_hold_days, t.long_hold_days
    ah_cost = t.ah_extra_cost_bp / 1e4

    def d0(c: Call, b: Bars) -> int | None:
        return b.index(c.decision_day)

    def fixed(kind: str, hold: int, hedge: bool = False) -> Rule:
        def f(c: Call, b: Bars, spy: Bars, last: int) -> Trade | None:
            i = d0(c, b)
            if i is None:
                return None
            e = Entry(i, kind)
            return make_trade(c, b, e, exit_fixed(b, e, hold, last), spy=spy if hedge else None)
        return f

    def filtered(pred: Callable[[Call], bool], inner: Rule) -> Rule:
        return lambda c, b, spy, last: inner(c, b, spy, last) if pred(c) else None

    def stops(c: Call, b: Bars, spy: Bars, last: int) -> Trade | None:
        i = d0(c, b)
        if i is None or c.daily_vol <= 0:
            return None
        e = Entry(i, "open")
        return make_trade(c, b, e, exit_stops(b, e, c.side, c.daily_vol, t.stop_sigma,
                                              t.target_sigma, h20, last))

    def trailing(c: Call, b: Bars, spy: Bars, last: int) -> Trade | None:
        i = d0(c, b)
        if i is None or c.daily_vol <= 0:
            return None
        e = Entry(i, "open")
        return make_trade(c, b, e, exit_trailing(b, e, c.side, c.daily_vol, t.trail_sigma,
                                                 h20, last))

    def fade(c: Call, b: Bars, spy: Bars, last: int) -> Trade | None:
        i = d0(c, b)
        if i is None:
            return None
        e = Entry(i, "open")
        return make_trade(c, b, e, exit_fade(b, e, c.side, h1, h20, last))

    def sized(c: Call, b: Bars, spy: Bars, last: int) -> Trade | None:
        tr = fixed("open", h1)(c, b, spy, last)
        n = size_notional(c, t.size_target_daily_vol, t.size_ref_conviction)
        return None if tr is None or n <= 0 else with_notional(tr, n)

    out: dict[str, Rule] = {
        "B": fixed("open", h1),
        "E1": filtered(gap_agrees, fixed("close", h1)),
        "E2": filtered(lambda c: underreacted(c, t.underreaction_max_z), fixed("open", h1)),
    }

    def from_minute(key: str, extra: float) -> Rule:
        def f(c: Call, b: Bars, spy: Bars, last: int) -> Trade | None:
            assert intraday is not None
            hit = intraday.prices.get(acc_of[id(c)], {}).get(key)
            i = d0(c, b)
            if hit is None or i is None:
                return None
            e = Entry(i, "price", hit[0])
            return make_trade(c, b, e, exit_fixed(b, e, h1, last), extra_entry_cost=extra)
        return f

    if intraday is not None:
        for lat in t.ah_latency_schedule:
            out[f"E3@{lat}"] = from_minute(f"ah{lat}", ah_cost)
        out["E4"] = from_minute("delayed", 0.0)
    for hold in sorted({0, h1, 5, h20}):
        out[f"X1@{hold}"] = fixed("open", hold, hedge=True)
    out[f"H@{h20}"] = fixed("open", h20)
    out["X2"], out["X3"], out["X4"], out["S1"] = stops, trailing, fade, sized
    return out


def labels(cfg: Config) -> dict[str, str]:
    t = cfg.trade_opt
    d = {
        "B": f"Baseline: open of day 0 to close of day {t.baseline_hold_days}",
        "E1": "E1 Enter at the day-0 close, only when the gap agrees",
        "E2": f"E2 Underreaction: gap under {t.underreaction_max_z:g} vol in the call's "
              "direction",
        "E4": f"E4 Enter {t.delayed_entry_minutes} min after the open (bar VWAP)",
        f"H@{t.long_hold_days}": f"Hold to day {t.long_hold_days}, unhedged (reference)",
        "X2": f"X2 Stop {t.stop_sigma:g} vol / target {t.target_sigma:g} vol, max "
              f"{t.long_hold_days} days",
        "X3": f"X3 Trailing stop {t.trail_sigma:g} vol, max {t.long_hold_days} days",
        "X4": f"X4 Fade: out at day {t.baseline_hold_days} unless up, else day "
              f"{t.long_hold_days}",
        "S1": "S1 Sized by vol and conviction (baseline timing)",
    }
    for lat in t.ah_latency_schedule:
        p = " (primary)" if lat == t.ah_latency_minutes else ""
        d[f"E3@{lat}"] = f"E3 After hours, {lat} min after the filing{p}"
    for hold in sorted({0, t.baseline_hold_days, 5, t.long_hold_days}):
        d[f"X1@{hold}"] = f"X1 SPY-hedged, hold to day {hold}"
    return d


# ---------- stats ----------

def basket_daily(series: dict[str, Bars], days: list[date]) -> dict[date, float]:
    out = {}
    for d in days:
        rets = []
        for b in series.values():
            i = b.index(d)
            if i:
                rets.append(b.close[i] / b.close[i - 1] - 1)
        out[d] = sum(rets) / len(rets) if rets else 0.0
    return out


def boot_ci(xs: list[float], reps: int, rng: random.Random) -> tuple[float, float]:
    """Percentile 95% interval of the mean, resampling trades."""
    n = len(xs)
    means = sorted(sum(rng.choices(xs, k=n)) / n for _ in range(reps))
    return means[int(0.025 * reps)], means[int(0.975 * reps) - 1]


def book_sharpe(trades: list[Trade], days: list[date], cost: float,
                hedge_cost: float) -> float | None:
    return performance(daily_book(trades, days, cost, hedge_cost)).sharpe if trades else None


def row(label: str, trades: list[Trade], days: list[date], basket: dict[date, float],
        cost: float, hedge_cost: float, reps: int, rng: random.Random) -> str:
    if not trades:
        return f"| {label} | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |"
    nets = [trade_net(t, cost, hedge_cost) for t in trades]
    lo, hi = boot_ci(nets, reps, rng) if len(nets) > 1 else (nets[0], nets[0])
    alphas = []
    for t, net in zip(trades, nets, strict=True):
        if t.hedge_legs:
            alphas.append(net)  # already market-neutral
            continue
        bv = 1.0
        for d, _ in t.legs:
            bv *= 1 + basket.get(d, 0.0)
        alphas.append(net - t.call.side * (bv - 1))
    n = len(nets)
    m = sum(nets) / n
    sd = sqrt(sum((x - m) ** 2 for x in nets) / (n - 1)) if n > 1 else 0.0
    tstat = "n/a" if sd == 0 else f"{m / (sd / sqrt(n)):+.2f}"
    p = performance(daily_book(trades, days, cost, hedge_cost))
    sharpe = "n/a" if p.sharpe is None else f"{p.sharpe:+.2f}"
    return (f"| {label} | {n} | {m:+.2%} | {lo:+.2%} to {hi:+.2%} | {tstat} | "
            f"{sum(x > 0 for x in nets) / n:.0%} | {sum(alphas) / n:+.2%} | {p.total:+.1%} | "
            f"{sharpe} | {p.max_drawdown:+.1%} |")


HEAD = ["| Rule | Trades | Mean net per trade | 95% CI of the mean | t | Hit rate | Vs basket "
        "per trade | Book return | Book Sharpe | Book max drawdown |",
        "|---|---|---|---|---|---|---|---|---|---|"]


def build_trades(calls: list[Call], rule: Rule, series: dict[str, Bars], spy: Bars,
                 days: list[date]) -> list[Trade]:
    trades = []
    for c in calls:
        b = series.get(c.symbol)
        if b is None or not days[0] <= c.decision_day <= days[-1]:
            continue
        tr = rule(c, b, spy, last_index(b, days[-1]))
        if tr is not None and tr.legs[0][0] >= days[0]:
            trades.append(tr)
    return trades


def section(title: str, note: str, calls: list[Call], rs: dict[str, Rule], lab: dict[str, str],
            series: dict[str, Bars], spy: Bars, days: list[date], cfg: Config,
            log: list[dict[str, object]], rng: random.Random) -> list[str]:
    cost = cfg.costs_bp.large_cap / 1e4
    hedge_cost = cfg.trade_opt.hedge_cost_bp / 1e4
    basket = basket_daily(series, days)
    bp = performance(basket)
    lines = [f"### {title}", "", note, "",
             f"Basket of the same companies, buy and hold: {bp.total:+.1%}, Sharpe "
             f"{bp.sharpe:+.2f}, max drawdown {bp.max_drawdown:+.1%}.", "", *HEAD]
    for key, rule in rs.items():
        trades = build_trades(calls, rule, series, spy, days)
        for tr in trades:
            log.append({"section": title, "rule": key, "symbol": tr.call.symbol,
                        "decision_day": tr.call.decision_day.isoformat(), "side": tr.call.side,
                        "notional": round(tr.notional, 4), "entry_leg": tr.legs[0][0],
                        "exit_leg": tr.legs[-1][0], "gross": round(tr.gross, 6),
                        "net": round(trade_net(tr, cost, hedge_cost), 6)})
        lines.append(row(lab[key], trades, days, basket, cost, hedge_cost,
                         cfg.trade_opt.bootstrap_reps, rng))
    return [*lines, ""]


Period = tuple[str, list[Call], dict[str, Rule], list[date], dict[str, Bars], Bars]


def consistency(periods: list[Period], lab: dict[str, str], cfg: Config) -> list[str]:
    """Book Sharpe of every rule in every period, and how often it beats the baseline."""
    cost = cfg.costs_bp.large_cap / 1e4
    hedge_cost = cfg.trade_opt.hedge_cost_bp / 1e4
    keys = list(periods[0][2])
    for _, _, rs, _, _, _ in periods[1:]:
        keys += [k for k in rs if k not in keys]
    table: dict[str, list[float | None]] = {k: [] for k in keys}
    for _, calls, rs, days, series, spy in periods:
        for k in keys:
            table[k].append(book_sharpe(build_trades(calls, rs[k], series, spy, days), days,
                                        cost, hedge_cost) if k in rs else None)
    names = [p[0] for p in periods]
    lines = ["| Rule | " + " | ".join(names) + " | Beats baseline |",
             "|---|" + "---|" * (len(names) + 1)]
    base = table["B"]
    for k in keys:
        cells = ["n/a" if v is None else f"{v:+.2f}" for v in table[k]]
        pairs = [(v, b) for v, b in zip(table[k], base, strict=True)
                 if v is not None and b is not None]
        wins = "-" if k == "B" else f"{sum(v > b for v, b in pairs)} of {len(pairs)}"
        lines.append(f"| {lab[k]} | " + " | ".join(cells) + f" | {wins} |")
    return lines


# ---------- intraday ----------

def first_bar_at(bars: list[Bar], when: datetime) -> Bar | None:
    return next((b for b in bars if b.start_et >= when), None)


def fetch_intraday(cfg: Config, secrets: dict[str, str], ev: pl.DataFrame,
                   raw: dict[str, dict[date, tuple[float, float]]],
                   adj: dict[str, Bars]) -> Intraday:
    """E3 and E4 entry prices for each event, on the adjusted daily basis."""
    client = AlpacaClient.build(cfg.alpaca, DiskCache(cfg.paths.cache_dir),
                                secrets["ALPACA_API_KEY"], secrets["ALPACA_SECRET_KEY"])
    t = cfg.trade_opt
    out: dict[str, dict[str, tuple[float, datetime]]] = {}
    checks, priced = [], []
    for sym, acc, rel, dec, timing in ev.select("symbol", "accession", "release_ts",
                                                "decision_ts", "timing").iter_rows():
        day0 = dec.date()
        bars = client.bars_et(sym, rel - timedelta(minutes=2),
                              datetime.combine(day0, time(10, 45)))
        def adjusted(bar: Bar, b: Bars = adj[sym], r: dict[date, tuple[float, float]] = raw[sym],
                     day0: date = day0) -> float | None:
            """Minute-bar VWAP on the adjusted daily basis of the bar's trading day."""
            d = bar.start_et.date()
            d = d if d in r else day0  # a pre-market bar on day 0
            i = b.index(d)
            if i is None or d not in r:
                return None
            return bar.vwap * b.close[i] / r[d][1]

        got: dict[str, tuple[float, datetime]] = {}
        for lat in t.ah_latency_schedule:
            bar = first_bar_at(bars, rel + timedelta(minutes=lat))
            if bar is not None:
                assert bar.start_et >= rel  # point in time: never before the filing
                p = adjusted(bar)
                if p is not None:
                    got[f"ah{lat}"] = (p, bar.start_et)
        bar = first_bar_at(bars, datetime.combine(day0, OPEN)
                           + timedelta(minutes=t.delayed_entry_minutes))
        if bar is not None and bar.start_et.date() == day0:
            p = adjusted(bar)
            if p is not None:
                got["delayed"] = (p, bar.start_et)
        open_bar = first_bar_at(bars, datetime.combine(day0, OPEN))
        if open_bar is not None and open_bar.start_et == datetime.combine(day0, OPEN) \
                and day0 in raw[sym]:
            checks.append(abs(open_bar.open / raw[sym][day0][0] - 1))
        prior = [d for d in raw[sym] if d < day0]
        at = first_bar_at(bars, rel)
        if prior and at is not None and day0 in raw[sym]:
            prev_close, day0_open = raw[sym][max(prior)][1], raw[sym][day0][0]
            if abs(day0_open / prev_close - 1) >= 0.01:
                priced.append((timing, (at.open - prev_close) / (day0_open - prev_close)))
        out[acc] = got
    return Intraday(out, checks, priced)


def priced_lines(priced: list[tuple[str, float]]) -> list[str]:
    lines = ["### How much is priced before the filing posts", "",
             "Share of the move from the prior close to the day-0 open already done at the "
             "first 1-minute bar at or after EDGAR acceptance. Companies put the release on "
             "the newswire first, so the market moves before the filing exists. Events with a "
             "gap of at least 1%.", "",
             "| Release timing | Events | Median share done | Middle half |", "|---|---|---|---|"]
    for timing, name in (("amc", "After the close"), ("bmo", "Before the open")):
        x = sorted(v for t, v in priced if t == timing)
        if x:
            lines.append(f"| {name} | {len(x)} | {x[len(x) // 2]:.0%} | "
                         f"{x[len(x) // 4]:.0%} to {x[3 * len(x) // 4]:.0%} |")
    return [*lines, ""]


# ---------- main ----------

def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    args = p.parse_args()
    cfg, secrets = startup(args.config, "ALPACA_API_KEY", "ALPACA_SECRET_KEY")
    pc, t = cfg.portfolio, cfg.trade_opt
    events = load_events(cfg).filter(~pl.col("holdout") & pl.col("exclude_reason").is_null())
    prices = read_dataset(cfg.paths.data_dir, "prices")
    unadj = read_dataset(cfg.paths.data_dir, "prices_unadjusted")
    if prices is None or unadj is None:
        raise FileNotFoundError("prices datasets missing")
    symbols = sorted(events["symbol"].unique().to_list())
    post_year = cfg.holdout_year + 1

    def load(years_kept: pl.Expr) -> tuple[dict[str, Bars], Bars,
                                           dict[str, dict[date, tuple[float, float]]]]:
        px, ux = prices.filter(years_kept), unadj.filter(years_kept)
        ser = {s: to_bars(px.filter(pl.col("symbol") == s)) for s in symbols}
        sp = to_bars(px.filter(pl.col("symbol") == cfg.universe.benchmark))
        rw = {s: {d: (o, c) for d, o, c in ux.filter(pl.col("symbol") == s)
                  .select("date", "open", "close").drop_nulls().iter_rows()} for s in symbols}
        return ser, sp, rw

    yr = pl.col("date").dt.year()
    series, spy, raw = load(yr < cfg.holdout_year)  # rule 2: the holdout year is never read
    series26, spy26, raw26 = load(yr == post_year)  # post-cutoff, its own series
    lab = labels(cfg)
    log: list[dict[str, object]] = []

    def days_in(years: list[int]) -> list[date]:
        return [d for d in spy.dates if d.year in years]

    def make_calls(df: pl.DataFrame, side: pl.Expr, conv: pl.Expr,
                   ser: dict[str, Bars] | None = None,
                   sp: Bars | None = None) -> tuple[list[Call], dict[int, str]]:
        """A null ewma_vol (its lookback would read the sealed year) gives vol 0: the
        vol-based rules skip that call, the others keep it."""
        ser, sp = ser or series, sp or spy
        calls, acc_of = [], {}
        rows = df.with_columns(side.alias("_side"), conv.alias("_conv")).filter(
            pl.col("_side") != 0)
        for sym, acc, dec, sd, cv, vol in rows.select(
                "symbol", "accession", "decision_ts", "_side", "_conv", "ewma_vol").iter_rows():
            if sym not in ser:
                continue
            c = Call(sym, dec.date(), int(sd), daily_vol(vol) if vol else 0.0, float(cv),
                     gap_xs(ser[sym], sp, dec.date()))
            calls.append(c)
            acc_of[id(c)] = acc
        return calls, acc_of

    lines = ["# Trade optimization arm", "",
             "Each rule changes one thing against the baseline (enter at the day-0 open, exit "
             f"at the day-{t.baseline_hold_days} close) and runs once with settings fixed in "
             "config `trade_opt` before any result. Costs "
             f"{cfg.costs_bp.large_cap:g} bp each way; SPY hedge leg {t.hedge_cost_bp:g} bp each "
             f"way; extended-hours entries add {t.ah_extra_cost_bp:g} bp. 'Vs basket per trade' "
             "is the trade's net return minus the equal-weight basket of the same companies "
             "over the same days, signed by side (hedged rules: the hedged return itself). "
             "Book: capital split across open positions, cash otherwise.", ""]

    # Signals: the LLM agent (each scored year) and quant v4 (no LLM, 2016-24; SIP from 2016)
    conf = ((pl.col("agent_conf") >= pc.agent_min_confidence)
            & (pl.col("agent").abs() >= pc.agent_min_abs_score))
    conviction = pl.col("agent").abs() * pl.col("agent_conf")
    v4, _ = quant_v4_signal(v3_inputs(events, load_features(cfg, events), cfg), cfg, "v4")
    cal = in_window(v4, cfg)["signal"].drop_nulls()
    lo, hi = cal.quantile(pc.quant_tail_quantile), cal.quantile(1 - pc.quant_tail_quantile)
    q = v4.drop_nulls("signal").filter(pl.col("decision_ts").dt.year() >= 2016)
    tails = (pl.when(pl.col("signal") >= hi).then(1).when(pl.col("signal") <= lo).then(-1)
             .otherwise(0))
    cols = ("symbol", "accession", "release_ts", "decision_ts", "timing")
    agent_years: dict[int, pl.DataFrame] = {}
    for year in (2023, 2024, post_year):
        f = cfg.paths.reports_dir / f"agentic_arm_{year}_unmasked_runs.jsonl"
        if f.exists():
            agent_years[year] = events.join(agent_scores(f, "unmasked", with_confidence=True),
                                            on="accession")
    pre = [agent_years[y].select(cols) for y in agent_years if y < cfg.holdout_year]
    need = pl.concat([*pre, q.select(cols)]).unique("accession").sort("decision_ts")
    intraday = fetch_intraday(cfg, secrets, need, raw, series)
    if post_year in agent_years:
        post = fetch_intraday(cfg, secrets, agent_years[post_year].select(cols), raw26,
                              series26)
        intraday.prices.update(post.prices)
        intraday.open_check += post.open_check
        intraday.priced += post.priced
        need = pl.concat([need, agent_years[post_year].select(cols)])
    chk = sorted(intraday.open_check)
    med = chk[len(chk) // 2] if chk else float("nan")
    rng = random.Random(t.bootstrap_seed)
    lines += [f"Minute bars: Alpaca SIP for {need.height} events (2016-24, {post_year}). "
              "After-hours entry at the VWAP of the first 1-minute bar starting at or after "
              "EDGAR acceptance + latency, never before the filing. Data check: SIP 9:30 bar "
              f"open vs the daily open, median gap {med:.2%} over {len(chk)} events. 95% CI: "
              f"bootstrap over trades, {t.bootstrap_reps} resamples, fixed seed.", "",
              *priced_lines(intraday.priced)]

    def books_for(df: pl.DataFrame, ser: dict[str, Bars],
                  sp: Bars) -> dict[str, tuple[list[Call], dict[int, str]]]:
        return {
            "confident": make_calls(df, pl.when(conf).then(pl.col("agent").sign()).otherwise(0),
                                    conviction, ser, sp),
            "all": make_calls(df, pl.col("agent").sign(), conviction, ser, sp),
        }

    agent_sets = {}
    for year, df in sorted(agent_years.items()):
        ser, sp = (series26, spy26) if year == post_year else (series, spy)
        agent_sets[year] = (books_for(df, ser, sp), ser, sp)
    agent_books = {"Agent, confident calls": agent_sets[2024][0]["confident"],
                   "Agent, every event (sign of score)": agent_sets[2024][0]["all"]}
    for year, (bk, ser, sp) in agent_sets.items():
        tag = ("after the model's training cutoff: the clean test. January releases sit at "
               "the training-data cutoff. Events whose 60-day vol lookback would reach the "
               "sealed 2025 have no vol, so the vol-based rules (E2, X2, X3, S1) skip them"
               if year == post_year else
               "before the model's training cutoff, so every agent row is an upper bound")
        days = [d for d in sp.dates if d.year == year]
        lines += [f"## LLM agent, {year}", "",
                  f"Confident = |score| >= {pc.agent_min_abs_score} and confidence >= "
                  f"{pc.agent_min_confidence}. {year} is {tag}.", ""]
        for key, name in (("confident", "confident calls"), ("all", "every event (sign)")):
            calls, acc_of = bk[key]
            lines += section(f"Agent {year}, {name}", f"{len(calls)} calls.", calls,
                             rules(cfg, intraday, acc_of), lab, ser, sp, days, cfg, log, rng)

    w = cfg.calibration_window
    assert w is not None
    cal_years = list(range(w.start.year, w.end.year + 1))
    test_years = list(range(w.end.year + 1, cfg.holdout_year))
    quant_books = {"tails": (tails, "confident tails"), "all": (pl.col("signal").sign(),
                                                               "every event (sign)")}
    lines += ["## Quant v4, no LLM (each rule on a larger sample)", "",
              "No conviction score: S1 sizes by vol only. Quant v4 is fit on 2016-19, so "
              "those years are in-sample for the signal (not for the trade rules).", ""]
    quant_calls = {}
    for key, (side, name) in quant_books.items():
        calls, acc_of = make_calls(q, side, pl.lit(t.size_ref_conviction))
        quant_calls[key] = (calls, acc_of)
        for title, years in ((f"Quant v4 {name}, 2016-19", cal_years),
                             (f"Quant v4 {name}, 2020-24", test_years)):
            sub = [c for c in calls if c.decision_day.year in years]
            lines += section(title, f"{len(sub)} calls.", sub, rules(cfg, intraday, acc_of),
                             lab, series, spy, days_in(years), cfg, log, rng)

    # Consistency: does each rule beat the baseline across periods?
    h1 = [d for d in days_in([2024]) if d.month <= 6]
    h2 = [d for d in days_in([2024]) if d.month > 6]
    periods = []
    for label, key in (("Agent conf.", "Agent, confident calls"),
                       ("Agent all", "Agent, every event (sign of score)")):
        calls, acc_of = agent_books[key]
        rs = rules(cfg, intraday, acc_of)
        periods += [(f"{label} 2024 H1", calls, rs, h1, series, spy),
                    (f"{label} 2024 H2", calls, rs, h2, series, spy)]
    calls, acc_of = quant_calls["all"]
    rs = rules(cfg, intraday, acc_of)
    periods += [(f"Quant {y}", calls, rs, days_in([y]), series, spy)
                for y in range(2016, cfg.holdout_year)]
    lines += ["## Consistency across periods", "",
              "Book Sharpe of each rule in each period; 'Beats baseline' counts the periods "
              "where it is above the baseline's Sharpe. Agent: 2024 halves. Quant v4 every "
              "event: each year. A rule that only wins in one period is noise.", "",
              *consistency(periods, lab, cfg), ""]
    prepost: list[Period] = []
    for key, label in (("confident", "conf."), ("all", "all")):
        for year, (bk, ser, sp) in agent_sets.items():
            calls, acc_of = bk[key]
            prepost.append((f"Agent {label} {year}", calls, rules(cfg, intraday, acc_of),
                            [d for d in sp.dates if d.year == year], ser, sp))
    if post_year in agent_sets:
        lines += ["## Before vs after the training cutoff (agent)", "",
                  f"Book Sharpe by year. 2023 and 2024 are pre-cutoff; {post_year} is "
                  "post-cutoff. A rule that only works pre-cutoff may be riding memory.", "",
                  *consistency(prepost, lab, cfg), ""]

    out = cfg.paths.reports_dir / "trade_opt.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    trades_csv = cfg.paths.reports_dir / "trade_opt_trades.csv"
    with trades_csv.open("w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(log[0]))
        wr.writeheader()
        wr.writerows(log)
    print("\n".join(lines))
    print(f"wrote {out} and {trades_csv} ({len(log)} trades)")


if __name__ == "__main__":
    main()
