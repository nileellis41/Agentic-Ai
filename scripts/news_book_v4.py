"""News-arm book v4 ($100k, at most half invested): pre-earnings run-up on supportive news.

    uv run python scripts/news_book_v4.py fit     # calibration 2016-2019 only
    uv run python scripts/news_book_v4.py test    # 2026, frozen rule (SEEN-AFTER, see config)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).parent))
from news_book import KEYS, monthly, tbl, trade_summary  # noqa: E402
from news_portfolio import frame, spy_hold, table  # noqa: E402

from tc.data.store import read_dataset  # noqa: E402
from tc.news.book_v4 import Entry, RunupRule, V4Settings, load_v4, run_v4  # noqa: E402
from tc.news.config import load_news_config  # noqa: E402
from tc.news.panel import trading_calendar  # noqa: E402
from tc.news.portfolio import stats  # noqa: E402

CONFIG = Path("config/news_book_v4.yaml")
FROZEN_FILES = ["config/news_book_v4.yaml", "config/news_arm.yaml", "src/tc/news/book_v4.py",
                "src/tc/news/book.py", "src/tc/news/portfolio.py", "src/tc/news/panel.py",
                "src/tc/news/score.py", "scripts/news_book_v4.py", "scripts/news_book.py",
                "scripts/news_portfolio.py"]
KEYS4 = KEYS + ["avg_cash_usd"]


def file_hashes() -> dict[str, str]:
    return {f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in FROZEN_FILES}


def expected_days(earn: pl.DataFrame, cal: pl.DataFrame, p: V4Settings
                  ) -> tuple[pl.DataFrame, int]:
    """symbol, exp_idx: each filing + lag, mapped to the first session opening after it.
    Expected times that fall in a calendar gap (the sealed year) are dropped and counted."""
    e = (earn.select("symbol", t=pl.col("acceptance_et")
                     + pl.duration(days=p.expected_lag_days)).sort("t")
         .join_asof(cal.select("idx", "date", "open_ts").sort("open_ts"), left_on="t",
                    right_on="open_ts", strategy="forward"))
    gap = (pl.col("date") - pl.col("t").dt.date()).dt.total_days()
    ok = e.filter(pl.col("idx").is_not_null() & (gap <= p.max_map_gap_days))
    return ok.select("symbol", exp_idx=pl.col("idx")).unique(), e.height - ok.height


def inputs(years: tuple[int, int], p: V4Settings):
    ncfg, cfg = load_news_config(p.news_config)
    bars = read_dataset(cfg.paths.data_dir, "news_bars")
    bench = cfg.universe.benchmark
    cal = trading_calendar(bars.filter(pl.col("symbol") == bench), ncfg.panel)
    earn = read_dataset(cfg.paths.data_dir, "news_earnings_hist")
    exp, dropped = expected_days(earn, cal, p)
    df = frame(ncfg, cfg, years).join(cal.select("date", "idx"), on="date", how="left",
                                      suffix="_cal")
    # next expected reaction day strictly after today
    nxt = (df.select("symbol", "date", "idx_cal", key=pl.col("idx_cal") + 1).sort("key")
           .join_asof(exp.sort("exp_idx"), left_on="key", right_on="exp_idx", by="symbol",
                      strategy="forward"))
    df = df.join(nxt.select("symbol", "date", "exp_idx"), on=["symbol", "date"], how="left")
    seg = pl.col("date").dt.year() >= 2026  # moving averages never span the sealed year
    b = bars.filter(pl.col("symbol") != bench).sort("symbol", "date").with_columns(
        sma=pl.col("close").rolling_mean(p.momentum_days).over("symbol", seg))
    yb = b.filter(pl.col("date").dt.year().is_between(*years))
    px = {(r[0], r[1]): r[2:] for r in yb.select(
        "symbol", "date", "open", "high", "low", "close").iter_rows()}
    sma = {(r[0], r[1]): r[2] for r in yb.select("symbol", "date", "sma").iter_rows()
           if r[2] is not None}
    spy = {r[0]: r[1:] for r in bars.filter(
        (pl.col("symbol") == bench) & pl.col("date").dt.year().is_between(*years))
        .select("date", "open", "high", "low", "close").iter_rows()}
    days = sorted(set(df["date"].to_list()) & set(spy))
    if min(days).year < years[0] or max(days).year > years[1]:
        raise SystemExit("rows outside the requested period")
    idx = dict(cal.select("date", "idx").iter_rows())
    return ncfg, cfg, df, days, idx, px, sma, spy, dropped


def entries_for(df: pl.DataFrame, r: RunupRule, p: V4Settings, px: dict
                ) -> tuple[dict[date, list[Entry]], dict[str, int]]:
    s = df.filter(pl.col(p.signal).is_not_null() & (pl.col(p.signal) > p.threshold))
    counts = {"supportive_news": s.height}
    s = s.filter(pl.col("exp_idx").is_not_null())
    counts["with_expected_date"] = s.height
    s = s.with_columns(dte=pl.col("exp_idx") - pl.col("idx_cal")).filter(
        pl.col("dte").is_between(2, r.days_before))
    counts["in_window"] = s.height
    s = s.filter((pl.col("vol_obs") >= p.vol_min_obs) & (pl.col("vol") > 0))
    counts["with_vol"] = s.height
    out: dict[date, list[Entry]] = {}
    for sym, d, x, v, e in s.select("symbol", "date", p.signal, "vol", "exp_idx").sort(
            "date", "symbol").iter_rows():
        if (sym, d) in px:
            out.setdefault(d, []).append(Entry(sym, x, v, e))
    counts["entries"] = sum(len(v) for v in out.values())
    return out, counts


def grid(p: V4Settings) -> list[RunupRule]:
    return [RunupRule(b, s, t, e) for b in p.fit_days_before for s in p.fit_stop_mult
            for t in p.fit_take_mult for e in p.fit_earnings_exit]


def label(r: RunupRule, p: V4Settings) -> str:
    return (f"long when {p.signal} > {p.threshold} and expected earnings 2-{r.days_before} "
            f"days ahead; stop {r.stop_mult}σ, take {r.take_mult}σ, momentum "
            f"{p.momentum_days}d, earnings {r.earnings_exit}")


def bstats(daily: pl.DataFrame, p: V4Settings) -> dict:
    return {**stats(daily, p.start_equity_usd), "avg_cash_usd": float(daily["cash_usd"].mean())}


def body(daily: pl.DataFrame, trades: pl.DataFrame) -> list[str]:
    gross_r = daily["pnl"] + daily["cost"]
    held = trades["days_held"]
    return [f"Before costs: Sharpe {gross_r.mean() / gross_r.std() * 252 ** 0.5:.2f}. Trades: "
            f"{trades.height:,}; days held median {held.median():.0f}, mean {held.mean():.1f}, "
            f"max {held.max()}. Average invested: {daily['gross'].mean():.0%} of equity.", "",
            *trade_summary(trades), "## Monthly", "", tbl(monthly(daily)), ""]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["fit", "test"])
    args = ap.parse_args()
    p = load_v4(CONFIG)
    ncfg0, cfg0 = load_news_config(p.news_config)
    rd = cfg0.paths.reports_dir / "news_arm"
    fit_path, frozen_path = rd / "book_v4_fit.json", rd / "book_v4_frozen.txt"
    period = "calibration" if args.mode == "fit" else "post_cutoff"
    years = ncfg0.eval.periods[period]
    if args.mode == "test":
        if json.loads(frozen_path.read_text(encoding="utf-8")) != file_hashes():
            raise SystemExit("frozen files changed since the fit; refit and report the change")
    _, cfg, df, days, idx, px, sma, spy, dropped = inputs(years, p)

    if args.mode == "fit":
        rows = []
        for r in grid(p):
            ent, _ = entries_for(df, r, p, px)
            daily, trades, _ = run_v4(days, idx, ent, px, sma, spy, r, p)
            rows.append({"rule": r.__dict__, "label": label(r, p), "trades": trades.height,
                         **bstats(daily, p)})
        best = max(rows, key=lambda g: g["sharpe"] if g["sharpe"] is not None else -9e9)
        fit_path.write_text(json.dumps({"rule": best["rule"], "grid": rows,
                                        "trials": len(rows)}, indent=1, default=str),
                            encoding="utf-8")
        frozen_path.write_text(json.dumps(file_hashes(), indent=1), encoding="utf-8")
        r = RunupRule(**best["rule"])
        title = f"# News book v4 (pre-earnings run-up): calibration {years[0]}-{years[1]}"
        intro = f"In-sample, chosen from {len(rows)} rules: **{label(r, p)}**."
    else:
        fit = json.loads(fit_path.read_text(encoding="utf-8"))
        r = RunupRule(**fit["rule"])
        title = f"# News book v4 (pre-earnings run-up): {years[0]} (seen-after check)"
        intro = ("**Not a clean out-of-sample test** (designed after v1-v3's 2026 results were "
                 f"seen). Rule fit on 2016-2019, frozen, run once: **{label(r, p)}**.")
    ent, counts = entries_for(df, r, p, px)
    daily, trades, k = run_v4(days, idx, ent, px, sma, spy, r, p)
    st = bstats(daily, p)
    rows_out = [{"book": f"v4 {period}", **{k2: st[k2] for k2 in KEYS4}}]
    extra: list[str] = []
    if args.mode == "test":
        calib = next(g for g in fit["grid"] if g["rule"] == fit["rule"])
        rows_out.append({"book": "v4 calibration 2016-19", **{k2: calib[k2] for k2 in KEYS4}})
        bars = read_dataset(cfg.paths.data_dir, "news_bars")
        sh = spy_hold(bars, cfg.universe.benchmark, days, p.start_equity_usd)
        extra = [f"SPY buy and hold, same days: end equity ${sh['end_equity']:,.0f}, total "
                 f"return {sh['total_return']:.2%} (not hedged, fully invested).", ""]
    R = [title, "", intro, f"Long only, entry at the 16:00 close, own SPY hedge, at most "
         f"{p.max_gross:.0%} invested, {p.max_name_weight:.0%} per name.", "",
         "## Result", "", table(rows_out), "", *extra,
         f"Entry funnel: {counts}. Expected dates dropped (in the sealed-year gap): {dropped}. "
         f"Counts: {k.__dict__}.", "", *body(daily, trades)]
    if args.mode == "fit":
        top = sorted(json.loads(fit_path.read_text(encoding="utf-8"))["grid"],
                     key=lambda g: -(g["sharpe"] or -9e9))
        R += ["## Rule grid (calibration)", "",
              table([{"rule": g["label"], "trades": g["trades"], "sharpe": g["sharpe"],
                      "total_return": g["total_return"], "max_drawdown": g["max_drawdown"]}
                     for g in top])]
    tag = "calibration" if args.mode == "fit" else "2026"
    (rd / f"book_v4_{tag}.md").write_text("\n".join(R), encoding="utf-8")
    trades.write_csv(rd / f"book_v4_{tag}_trades.csv")
    daily.write_csv(rd / f"book_v4_{tag}_daily.csv")
    print("\n".join(R[:16]))


if __name__ == "__main__":
    main()
