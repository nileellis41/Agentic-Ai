"""News-arm book v2 ($100k): multi-day holds, stop-loss / take-profit. Fit, freeze, test once.

    uv run python scripts/news_book.py fit     # calibration 2016-2019 only
    uv run python scripts/news_book.py test    # post-cutoff 2026, frozen rule, run once

fit:  runs every grid rule in config/news_book.yaml on calibration only, picks the best net
      Sharpe, writes book_fit.json, file hashes (book_frozen.txt) and the calibration report
      with its trade log. No post-cutoff row is read.
test: refuses unless the hashes match, then runs the frozen rule on 2026 and writes
      book_post_cutoff.md and the 2026 trade log.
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
from news_portfolio import frame, spy_hold, table  # noqa: E402

from tc.data.store import read_dataset  # noqa: E402
from tc.news.book import (  # noqa: E402
    Bar,
    BookSettings,
    Rule,
    Signal,
    load_book_settings,
    run_book,
)
from tc.news.config import load_news_config  # noqa: E402
from tc.news.portfolio import stats  # noqa: E402

BOOK_CONFIG = Path("config/news_book.yaml")
FROZEN_FILES = ["config/news_book.yaml", "config/news_arm.yaml", "src/tc/news/book.py",
                "src/tc/news/portfolio.py", "src/tc/news/panel.py", "src/tc/news/score.py",
                "scripts/news_book.py", "scripts/news_portfolio.py"]
KEYS = ["end_equity", "total_return", "ann_return", "ann_vol", "sharpe", "t_stat",
        "max_drawdown", "hit_rate", "names_per_day", "gross", "costs_usd_approx", "days_braked"]


def file_hashes() -> dict[str, str]:
    return {f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in FROZEN_FILES}


def inputs(years: tuple[int, int]) -> tuple[pl.DataFrame, list[date], dict, dict]:
    ncfg, cfg = load_news_config(load_book_settings(BOOK_CONFIG).news_config)
    df = frame(ncfg, cfg, years)
    bars = read_dataset(cfg.paths.data_dir, "news_bars").filter(
        pl.col("date").dt.year().is_between(*years))
    bench = cfg.universe.benchmark
    spy = {r[0]: r[1:] for r in bars.filter(pl.col("symbol") == bench)
           .select("date", "open", "high", "low", "close").iter_rows()}
    px: dict[tuple[str, date], Bar] = {
        (r[0], r[1]): r[2:] for r in bars.filter(pl.col("symbol") != bench)
        .select("symbol", "date", "open", "high", "low", "close").iter_rows()}
    days = sorted(set(df["date"].to_list()) & set(spy))
    if max(days).year > years[1] or min(days).year < years[0]:
        raise SystemExit("rows outside the requested period")
    return df, days, px, spy


def signals_for(df: pl.DataFrame, rule: Rule, p: BookSettings) -> tuple[dict, int]:
    ok = df.filter(pl.col(rule.signal).is_not_null()
                   & (pl.col(rule.signal).abs() > rule.threshold))
    no_vol = ok.filter((pl.col("vol_obs") < p.vol_min_obs) | ~(pl.col("vol") > 0)).height
    ok = ok.filter((pl.col("vol_obs") >= p.vol_min_obs) & (pl.col("vol") > 0))
    out: dict[date, list[Signal]] = {}
    for sym, d, x, v in ok.select("symbol", "date", rule.signal, "vol").sort(
            "date", "symbol").iter_rows():
        out.setdefault(d, []).append(Signal(sym, x, v))
    return out, no_vol


def grid(p: BookSettings) -> list[Rule]:
    return [Rule(s, t, h, sm, tm) for s in p.fit_signals for t in p.fit_thresholds
            for h in p.fit_hold_days for sm in p.fit_stop_vol_mult for tm in p.fit_take_vol_mult]


def rule_label(r: Rule) -> str:
    stop = "none" if r.stop_mult is None else f"{r.stop_mult}σ"
    take = "none" if r.take_mult is None else f"{r.take_mult}σ"
    return f"{r.signal} > {r.threshold}, hold {r.hold_days}d, stop {stop}, target {take}"


def tbl(d: pl.DataFrame) -> str:
    return table(d.with_columns(pl.col(pl.Date).cast(pl.Utf8)).to_dicts()) if d.height else ""


def trade_summary(trades: pl.DataFrame) -> list[str]:
    by_reason = (trades.group_by("exit_reason")
                 .agg(trades=pl.len(), avg_days=pl.col("days_held").mean(),
                      hit_rate=(pl.col("pnl_usd_gross") > 0).mean(),
                      pnl_gross=pl.col("pnl_usd_gross").sum(), cost=pl.col("cost_usd").sum(),
                      pnl_net=pl.col("pnl_usd_net").sum()).sort("exit_reason"))
    by_side = (trades.group_by("side")
               .agg(trades=pl.len(), avg_notional=pl.col("notional_usd").abs().mean(),
                    hit_rate=(pl.col("pnl_usd_gross") > 0).mean(),
                    pnl_gross=pl.col("pnl_usd_gross").sum(), cost=pl.col("cost_usd").sum(),
                    pnl_net=pl.col("pnl_usd_net").sum()).sort("side"))
    names = (trades.group_by("symbol")
             .agg(trades=pl.len(), pnl_net=pl.col("pnl_usd_net").sum()).sort("pnl_net"))
    show = ["entry_date", "exit_date", "symbol", "side", "signal", "days_held", "exit_reason",
            "notional_usd", "stock_ret", "spy_ret", "pnl_usd_net"]
    s = trades.sort("pnl_usd_net")
    return ["## Trades by exit reason (USD)", "", tbl(by_reason), "",
            "## Longs vs shorts (USD)", "", tbl(by_side), "",
            "## Names: 10 worst, 10 best (net USD)", "", tbl(names.head(10)), "",
            tbl(names.tail(10).reverse()), "",
            "## 10 worst and 10 best trades", "", tbl(s.head(10).select(show)), "",
            tbl(s.tail(10).reverse().select(show)), ""]


def monthly(daily: pl.DataFrame) -> pl.DataFrame:
    return (daily.with_columns(m=pl.col("date").dt.strftime("%Y-%m"))
            .group_by("m").agg(ret=(1 + pl.col("pnl")).product() - 1,
                               end_equity=pl.col("equity").last(),
                               positions=pl.col("names").mean()).sort("m"))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["fit", "test"])
    args = ap.parse_args()
    p = load_book_settings(BOOK_CONFIG)
    ncfg, cfg = load_news_config(p.news_config)
    rd = cfg.paths.reports_dir / "news_arm"
    fit_path, frozen_path = rd / "book_fit.json", rd / "book_frozen.txt"

    if args.mode == "fit":
        years = ncfg.eval.periods["calibration"]
        df, days, px, spy = inputs(years)
        rows = []
        for r in grid(p):
            sig, _ = signals_for(df, r, p)
            daily, trades, _ = run_book(days, sig, px, spy, r, p)
            st = stats(daily, p.start_equity_usd)
            rows.append({"rule": r.__dict__, "label": rule_label(r), "trades": trades.height,
                         **st})
        best = max(rows, key=lambda g: g["sharpe"] if g["sharpe"] is not None else -9e9)
        positive = sum(1 for g in rows if (g["sharpe"] or 0) > 0)
        fit_path.write_text(json.dumps({"rule": best["rule"], "grid": rows,
                                        "trials": len(rows)}, indent=1, default=str),
                            encoding="utf-8")
        frozen_path.write_text(json.dumps(file_hashes(), indent=1), encoding="utf-8")
        r = Rule(**best["rule"])
        sig, no_vol = signals_for(df, r, p)
        daily, trades, k = run_book(days, sig, px, spy, r, p)
        st = stats(daily, p.start_equity_usd)
        gross_r = daily["pnl"] + daily["cost"]
        top = sorted(rows, key=lambda g: -(g["sharpe"] or -9e9))
        R = [f"# News book v2: calibration {years[0]}-{years[1]} (${p.start_equity_usd:,.0f})",
             "", "In-sample: the rule below was chosen from "
             f"{len(rows)} combinations on these years ({positive} had a positive net Sharpe), "
             "and the model was trained on text covering them. The 2026 test is separate.", "",
             f"Chosen: **{rule_label(r)}**.", "",
             "## Summary", "", table([{k2: st[k2] for k2 in KEYS}]), "",
             f"Before costs: Sharpe {gross_r.mean() / gross_r.std() * 252 ** 0.5:.2f}. "
             f"Trades: {trades.height:,}. Signals without enough vol history: {no_vol}. "
             f"Counts: {k.__dict__}.", "",
             "## Top 15 of the grid (calibration net Sharpe)", "",
             table([{"rule": g["label"], "trades": g["trades"], "sharpe": g["sharpe"],
                     "total_return": g["total_return"], "max_drawdown": g["max_drawdown"]}
                    for g in top[:15]]), "",
             *trade_summary(trades), "## Monthly", "", tbl(monthly(daily)), "",
             "Trade log: `book_calibration_trades.csv`; daily book: "
             "`book_calibration_daily.csv`; full grid: `book_fit.json`."]
        (rd / "book_calibration.md").write_text("\n".join(R), encoding="utf-8")
        trades.write_csv(rd / "book_calibration_trades.csv")
        daily.write_csv(rd / "book_calibration_daily.csv")
        print("\n".join(R[:16]))
        print(f"frozen: {frozen_path}")
        return

    if not fit_path.exists() or not frozen_path.exists():
        raise SystemExit("run `fit` first")
    if json.loads(frozen_path.read_text(encoding="utf-8")) != file_hashes():
        raise SystemExit("frozen files changed since the fit; refit and report the change")
    fit = json.loads(fit_path.read_text(encoding="utf-8"))
    r = Rule(**fit["rule"])
    years = ncfg.eval.periods["post_cutoff"]
    df, days, px, spy = inputs(years)
    need = df.filter((pl.col("n_stories") > 0) & ~pl.col("earnings_window")).height
    have = df.filter(pl.col("sentiment").is_not_null()).height
    if have < need:
        raise SystemExit(f"post-cutoff scores incomplete: {have}/{need}")
    sig, no_vol = signals_for(df, r, p)
    daily, trades, k = run_book(days, sig, px, spy, r, p)
    st = stats(daily, p.start_equity_usd)
    calib = next(g for g in fit["grid"] if g["rule"] == fit["rule"])
    bars = read_dataset(cfg.paths.data_dir, "news_bars")
    spyh = spy_hold(bars, cfg.universe.benchmark, days, p.start_equity_usd)
    gross_r = daily["pnl"] + daily["cost"]
    R = [f"# News book v2: ${p.start_equity_usd:,.0f}, post-cutoff {years[0]}-{years[1]}", "",
         "Model DeepSeek V3-0324 (released 2025-03; 2025 sealed, so 2026 is unseen). Rule "
         f"frozen on calibration 2016-2019 out of {fit['trials']} combinations: "
         f"**{rule_label(r)}**. Run once.", "",
         "## Result", "",
         table([{"book": "v2 test 2026", **{k2: st[k2] for k2 in KEYS}},
                {"book": "v2 calibration 2016-19", **{k2: calib[k2] for k2 in KEYS}}]), "",
         f"Before costs (2026): Sharpe {gross_r.mean() / gross_r.std() * 252 ** 0.5:.2f}. "
         f"Trades: {trades.height:,}. Signals without enough vol history: {no_vol}. "
         f"Counts: {k.__dict__}.", "",
         f"SPY buy and hold, same days: end equity ${spyh['end_equity']:,.0f}, total return "
         f"{spyh['total_return']:.2%}, max drawdown {spyh['max_drawdown']:.2%} (not hedged).", "",
         *trade_summary(trades), "## Monthly", "", tbl(monthly(daily)), "",
         "Trade log: `book_post_cutoff_trades.csv`; daily book: `book_post_cutoff_daily.csv`."]
    (rd / "book_post_cutoff.md").write_text("\n".join(R), encoding="utf-8")
    trades.write_csv(rd / "book_post_cutoff_trades.csv")
    daily.write_csv(rd / "book_post_cutoff_daily.csv")
    print("\n".join(R))


if __name__ == "__main__":
    main()
