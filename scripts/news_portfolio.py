"""News-arm $100k portfolio backtest: fit on calibration, freeze, then the post-cutoff test.

    uv run python scripts/news_portfolio.py fit
    uv run python scripts/news_portfolio.py test

fit:  runs every (signal, threshold) pair in config `portfolio` on the calibration years
      (2016-2019) only, picks the best net Sharpe, and writes portfolio_fit.json plus file hashes
      of the code and config (portfolio_frozen.txt). No post-cutoff row is read.
test: refuses unless the hashes still match, then runs the frozen rule once on the
      post-cutoff period (2026) and writes portfolio_post_cutoff.md. Re-running replays the same
      result; changing any rule after seeing it needs a new fit and has to be reported.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import polars as pl

from tc.data.store import read_dataset
from tc.news.config import load_news_config
from tc.news.panel import trading_calendar
from tc.news.portfolio import ewma_vol, simulate, stats

FROZEN_FILES = ["config/news_arm.yaml", "src/tc/news/portfolio.py", "src/tc/news/panel.py",
                "src/tc/news/score.py", "scripts/news_portfolio.py"]
SCORE_TAGS = ["deepseek-v3-0324", "deepseek-v3-0324_2026"]


def file_hashes() -> dict[str, str]:
    return {f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in FROZEN_FILES}


def load_scores(rd: Path) -> pl.DataFrame:
    recs = []
    for tag in SCORE_TAGS:
        path = rd / f"scores_{tag}.jsonl"
        if path.exists():
            recs += [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    if not recs:
        raise SystemExit("no score files yet")
    return (pl.DataFrame([{k: r[k] for k in ("symbol", "date", "sentiment", "materiality")}
                          for r in recs]).with_columns(pl.col("date").str.to_date())
            .unique(["symbol", "date"], keep="first"))


def frame(ncfg, cfg, years: tuple[int, int]) -> pl.DataFrame:
    d = cfg.paths.data_dir
    panel = pl.read_parquet(d / "parquet" / "news_panel" / "panel.parquet")
    bars = read_dataset(d, "news_bars")
    cal = trading_calendar(bars.filter(pl.col("symbol") == cfg.universe.benchmark),
                           ncfg.panel)
    vol = ewma_vol(bars.filter(pl.col("symbol") != cfg.universe.benchmark), cal,
                   cfg.ewma.lambda_)
    scores = load_scores(cfg.paths.reports_dir / "news_arm")
    lo, hi = years
    p = panel.filter(pl.col("date").dt.year().is_between(lo, hi))
    # earnings-window days and days without news never carry a score
    return (p.join(scores, on=["symbol", "date"], how="left")
            .join(vol, on=["symbol", "date"], how="left")
            .with_columns(sentiment=pl.when(~pl.col("earnings_window"))
                          .then(pl.col("sentiment")))
            .with_columns(sent_x_mat=pl.col("sentiment") * pl.col("materiality")))


def coverage(df: pl.DataFrame) -> tuple[int, int]:
    need = df.filter((pl.col("n_stories") > 0) & ~pl.col("earnings_window")).height
    return df.filter(pl.col("sentiment").is_not_null()).height, need


def table(rows: list[dict]) -> str:
    cols = list(rows[0])
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join(
            "" if v is None else f"{v:,.4f}" if isinstance(v, float) else str(v)
            for v in r.values()) + " |")
    return "\n".join(out)


def spy_hold(bars: pl.DataFrame, bench: str, days: list, start: float) -> dict:
    s = bars.filter((pl.col("symbol") == bench) & pl.col("date").is_in(days)).sort("date")
    first_open, last_close = s["open"][0], s["close"][-1]
    eq = s["close"] / first_open * start
    return {"end_equity": float(eq[-1]), "total_return": float(last_close / first_open - 1),
            "max_drawdown": float((eq / eq.cum_max() - 1).min())}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["fit", "test"])
    ap.add_argument("--config", type=Path, default=Path("config/news_arm.yaml"))
    args = ap.parse_args()
    ncfg, cfg = load_news_config(args.config)
    p = ncfg.portfolio
    rd = cfg.paths.reports_dir / "news_arm"
    fit_path, frozen_path = rd / "portfolio_fit.json", rd / "portfolio_frozen.txt"

    if args.mode == "fit":
        df = frame(ncfg, cfg, ncfg.eval.periods["calibration"])
        have, need = coverage(df)
        if have < need:
            raise SystemExit(f"calibration scores incomplete: {have}/{need}")
        grid = []
        for sig in p.fit_signals:
            for thr in p.fit_thresholds:
                daily, _ = simulate(df, sig, thr, p)
                grid.append({"signal": sig, "threshold": thr,
                             **stats(daily, p.start_equity_usd)})
        best = max(grid, key=lambda g: g["sharpe"] if g["sharpe"] is not None else -9e9)
        fit = {"signal": best["signal"], "threshold": best["threshold"], "grid": grid,
               "calibration_scores": have}
        fit_path.write_text(json.dumps(fit, indent=1, default=str), encoding="utf-8")
        frozen_path.write_text(json.dumps(file_hashes(), indent=1), encoding="utf-8")
        print(table([{k: g[k] for k in ("signal", "threshold", "sharpe", "t_stat",
                                        "total_return", "max_drawdown", "names_per_day")}
                     for g in grid]))
        print(f"chosen: {best['signal']} > {best['threshold']} (frozen: {frozen_path})")
        return

    if not fit_path.exists() or not frozen_path.exists():
        raise SystemExit("run `fit` first")
    if json.loads(frozen_path.read_text(encoding="utf-8")) != file_hashes():
        raise SystemExit("frozen files changed since the fit; refit and report the change")
    fit = json.loads(fit_path.read_text(encoding="utf-8"))
    years = ncfg.eval.periods["post_cutoff"]
    df = frame(ncfg, cfg, years)
    have, need = coverage(df)
    if have < need:
        raise SystemExit(f"post-cutoff scores incomplete: {have}/{need}")
    daily, skipped = simulate(df, fit["signal"], fit["threshold"], p)
    base_df = df.with_columns(always_long=pl.when(pl.col("sentiment").is_not_null())
                              .then(pl.lit(1.0)))
    base, _ = simulate(base_df, "always_long", 0.0, p)
    calib = next(g for g in fit["grid"]
                 if g["signal"] == fit["signal"] and g["threshold"] == fit["threshold"])
    bars = read_dataset(cfg.paths.data_dir, "news_bars")
    spy = spy_hold(bars, cfg.universe.benchmark, daily["date"].to_list(), p.start_equity_usd)
    st, bs = stats(daily, p.start_equity_usd), stats(base, p.start_equity_usd)
    keys = ["end_equity", "total_return", "ann_return", "ann_vol", "sharpe", "t_stat",
            "max_drawdown", "hit_rate", "names_per_day", "gross", "costs_usd_approx",
            "days_traded", "days_braked"]
    monthly = (daily.with_columns(m=pl.col("date").dt.strftime("%Y-%m"))
               .group_by("m").agg(pnl=(1 + pl.col("pnl")).product() - 1,
                                  end_equity=pl.col("equity").last(),
                                  names=pl.col("names").mean()).sort("m"))
    R = [f"# News arm: ${p.start_equity_usd:,.0f} portfolio, post-cutoff {years[0]}-{years[1]}",
         "",
         f"Model {SCORE_TAGS[0]} (released 2025-03; 2025 sealed, so {years[0]} is unseen). "
         f"Rule frozen on calibration 2016-2019: trade `{fit['signal']}` when |signal| > "
         f"{fit['threshold']}. Intraday only (open to close), SPY-hedged, inverse-vol x "
         f"conviction sizing, {p.target_annual_vol:.0%} vol target, max {p.max_name_weight:.0%} "
         f"per name, gross <= {p.max_gross:.0%}, drawdown brake {p.drawdown_brake:.0%} -> x"
         f"{p.brake_factor}. Costs {p.cost_bp_side_stock} bp/side stocks, "
         f"{p.cost_bp_side_hedge} bp/side hedge. Scores used: {have:,}.", "",
         "## Result", "",
         table([{"book": "LLM news book (test)", **{k: st[k] for k in keys}},
                {"book": "Same rule, calibration 2016-19 (fit)", **{k: calib[k] for k in keys}},
                {"book": "Baseline: long every news name, hedged",
                 **{k: bs[k] for k in keys}}]), "",
         f"SPY buy and hold, same days: end equity ${spy['end_equity']:,.0f}, total return "
         f"{spy['total_return']:.2%}, max drawdown {spy['max_drawdown']:.2%} (not hedged; "
         "a market benchmark, not a like-for-like book).", "",
         f"Candidates skipped: {skipped}.", "",
         "## Monthly", "", table(monthly.to_dicts()), "",
         "## Calibration grid (the only fitted choices)", "",
         table([{k: g[k] for k in ("signal", "threshold", "sharpe", "t_stat", "total_return",
                                   "max_drawdown", "names_per_day")} for g in fit["grid"]])]
    out = rd / "portfolio_post_cutoff.md"
    out.write_text("\n".join(R), encoding="utf-8")
    daily.write_csv(rd / "portfolio_post_cutoff_daily.csv")
    print("\n".join(R))


if __name__ == "__main__":
    main()
