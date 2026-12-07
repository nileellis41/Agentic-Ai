"""News-arm calibration report (2016-2019 only): the frozen rule's book, trade by trade.

    uv run python scripts/news_calib_report.py

Replays the rule chosen by `news_portfolio.py fit` on the calibration years and writes
  reports/news_arm/calibration_report.md       summary, costs, years, months, names, sample days
  reports/news_arm/calibration_trades.csv      one row per position (date, symbol, weight, $, P&L)
  reports/news_arm/calibration_daily.csv       one row per day (equity, gross, net, cost)
It reads no post-cutoff row and changes no frozen file. The trade replay must match
`simulate` to the cent, or the script stops.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).parent))
from news_portfolio import frame, table  # noqa: E402

from tc.news.config import PortfolioSettings, load_news_config  # noqa: E402
from tc.news.portfolio import day_weights, simulate, stats  # noqa: E402

COST_GRID_BP = [0.0, 1.0, 2.0, 5.0, 10.0]


def trade_log(df: pl.DataFrame, signal: str, threshold: float, p: PortfolioSettings
              ) -> pl.DataFrame:
    """Same loop as `simulate`, but one row per position."""
    c = df.filter(pl.col(signal).is_not_null() & (pl.col(signal).abs() > threshold)
                  & (pl.col("vol_obs") >= p.vol_min_obs) & (pl.col("vol") > 0)
                  & pl.col("ret_oc_xs").is_not_null())
    by_day = {d[0]: g for d, g in c.partition_by("date", as_dict=True).items()}
    equity = peak = p.start_equity_usd
    rows: list[dict] = []
    for d in sorted(df["date"].unique().to_list()):
        g = by_day.get(d)
        if g is None or g.height < p.min_names_per_day:
            continue
        braked = equity < peak * (1 - p.drawdown_brake)
        w = day_weights(g, signal, p)
        if braked:
            w = {s: x * p.brake_factor for s, x in w.items()}
        info = {r["symbol"]: r for r in g.iter_rows(named=True)}
        net = sum(w.values())
        hedge_cost = 2 * abs(net) * p.cost_bp_side_hedge / 1e4
        day_pnl = 0.0
        for s, x in w.items():
            r = info[s]
            cost = 2 * abs(x) * p.cost_bp_side_stock / 1e4
            pnl = x * r["ret_oc_xs"]
            day_pnl += pnl - cost
            rows.append({"date": d, "symbol": s, "side": "long" if x > 0 else "short",
                         signal: r[signal], "sentiment": r["sentiment"],
                         "materiality": r["materiality"], "n_stories": r["n_stories"],
                         "vol_daily": r["vol"], "weight": x,
                         "notional_usd": x * equity, "ret_oc_xs": r["ret_oc_xs"],
                         "pnl_usd_gross": pnl * equity, "cost_usd": cost * equity,
                         "pnl_usd_net": (pnl - cost) * equity, "braked": braked,
                         "equity_open": equity})
        day_pnl -= hedge_cost
        rows.append({"date": d, "symbol": "SPY (hedge)", "side": "long" if net < 0 else "short",
                     "weight": -net, "notional_usd": -net * equity,
                     "cost_usd": hedge_cost * equity, "pnl_usd_net": -hedge_cost * equity,
                     "braked": braked, "equity_open": equity})
        equity *= 1 + day_pnl
        peak = max(peak, equity)
    return pl.DataFrame(rows, infer_schema_length=None)


def with_cost(p: PortfolioSettings, bp: float) -> PortfolioSettings:
    return p.model_copy(update={"cost_bp_side_stock": bp,
                                "cost_bp_side_hedge": min(bp, p.cost_bp_side_hedge)})


def main() -> None:
    ncfg, cfg = load_news_config(Path("config/news_arm.yaml"))
    p = ncfg.portfolio
    rd = cfg.paths.reports_dir / "news_arm"
    fit = json.loads((rd / "portfolio_fit.json").read_text(encoding="utf-8"))
    sig, thr = fit["signal"], fit["threshold"]
    years = ncfg.eval.periods["calibration"]
    df = frame(ncfg, cfg, years)
    if df["date"].dt.year().max() > years[1]:
        raise SystemExit("post-calibration rows in the frame")

    daily, skipped = simulate(df, sig, thr, p)
    trades = trade_log(df, sig, thr, p)
    end_sim = float(daily["equity"][-1])
    by_day = trades.group_by("date").agg(pl.col("pnl_usd_net").sum()).sort("date")
    eq = p.start_equity_usd
    for (_, x) in by_day.iter_rows():
        eq += x
    if abs(eq - end_sim) > 0.01:
        raise SystemExit(f"trade replay {eq:,.2f} != simulate {end_sim:,.2f}")
    st = stats(daily, p.start_equity_usd)
    t = daily.filter(pl.col("names") > 0)
    gross_r = t["pnl"] + t["cost"]

    stocks = trades.filter(pl.col("symbol") != "SPY (hedge)")
    cost_rows = []
    for bp in COST_GRID_BP:
        dd, _ = simulate(df, sig, thr, with_cost(p, bp))
        s = stats(dd, p.start_equity_usd)
        cost_rows.append({"stock_bp_per_side": bp, "end_equity": s["end_equity"],
                          "sharpe": s["sharpe"], "total_return": s["total_return"],
                          "max_drawdown": s["max_drawdown"]})
    yearly = (daily.with_columns(y=pl.col("date").dt.year())
              .group_by("y").agg(ret=(1 + pl.col("pnl")).product() - 1,
                                 gross_ret=(1 + pl.col("pnl") + pl.col("cost")).product() - 1,
                                 end_equity=pl.col("equity").last(),
                                 days_traded=(pl.col("names") > 0).sum(),
                                 names=pl.col("names").filter(pl.col("names") > 0).mean())
              .sort("y"))
    monthly = (daily.with_columns(m=pl.col("date").dt.strftime("%Y-%m"))
               .group_by("m").agg(ret=(1 + pl.col("pnl")).product() - 1,
                                  end_equity=pl.col("equity").last()).sort("m"))
    sides = (stocks.group_by("side")
             .agg(positions=pl.len(), avg_notional=pl.col("notional_usd").abs().mean(),
                  hit_rate=(pl.col("pnl_usd_gross") > 0).mean(),
                  pnl_gross=pl.col("pnl_usd_gross").sum(), cost=pl.col("cost_usd").sum(),
                  pnl_net=pl.col("pnl_usd_net").sum()).sort("side"))
    names = (stocks.group_by("symbol")
             .agg(positions=pl.len(), longs=(pl.col("side") == "long").sum(),
                  pnl_gross=pl.col("pnl_usd_gross").sum(), cost=pl.col("cost_usd").sum(),
                  pnl_net=pl.col("pnl_usd_net").sum()).sort("pnl_net"))
    big = stocks.sort("pnl_usd_net")
    show = ["date", "symbol", "side", sig, "n_stories", "weight", "notional_usd",
            "ret_oc_xs", "pnl_usd_net"]
    last_day = stocks["date"].max()
    sample = trades.filter(pl.col("date") == last_day).select(
        ["date", "symbol", "side", "weight", "notional_usd", "ret_oc_xs", "cost_usd",
         "pnl_usd_net"])

    def tbl(d: pl.DataFrame) -> str:
        return table(d.with_columns(pl.col(pl.Date).cast(pl.Utf8)).to_dicts())

    R = [f"# News arm: calibration book {years[0]}-{years[1]} (${p.start_equity_usd:,.0f})", "",
         "In-sample: the rule was chosen on these years, and the model (DeepSeek V3-0324) was "
         "trained on text covering them, so this is the best case. The 2026 test is not run.", "",
         f"Rule: trade `{sig}` when |signal| > {thr}; long positive, short negative. Each day "
         "at 09:00 ET, buy/short at the 09:30 open, close at the 16:00 close, hedge the net with "
         f"SPY. Weight = signal / EWMA vol, scaled to {p.target_annual_vol:.0%} annual vol, "
         f"max {p.max_name_weight:.0%} per name, gross <= {p.max_gross:.0%}, halve size after a "
         f"{p.drawdown_brake:.0%} drawdown. Costs {p.cost_bp_side_stock} bp/side stocks, "
         f"{p.cost_bp_side_hedge} bp/side SPY.", "",
         "## Summary", "",
         table([{"": "after costs", **{k: st[k] for k in (
             "end_equity", "total_return", "ann_return", "ann_vol", "sharpe", "t_stat",
             "max_drawdown", "hit_rate", "names_per_day", "gross", "days_traded",
             "days_braked")}}]), "",
         f"Before costs: {gross_r.mean() * 1e4:.2f} bp/day, Sharpe "
         f"{gross_r.mean() / gross_r.std() * math.sqrt(252):.2f}. Costs: "
         f"{t['cost'].mean() * 1e4:.2f} bp/day, ${st['costs_usd_approx']:,.0f} in total. "
         f"Positions: {stocks.height:,} stock positions over {t.height} days "
         f"(about {stocks.height / max(t.height, 1):.1f} a day) plus a SPY hedge each day.", "",
         f"Candidates skipped: {skipped}.", "",
         "## Cost sensitivity (same rule, calibration only)", "",
         table(cost_rows), "",
         "## By year", "", tbl(yearly), "",
         "## Longs vs shorts (USD)", "", tbl(sides), "",
         "## Names: 10 worst and 10 best by net P&L (USD)", "",
         tbl(names.head(10)), "", tbl(names.tail(10).reverse()), "",
         "## 10 worst and 10 best single positions", "",
         tbl(big.head(10).select(show)), "", tbl(big.tail(10).reverse().select(show)), "",
         f"## Sample day: the book on {last_day}", "", tbl(sample), "",
         "## Monthly", "", tbl(monthly), "",
         "Full trade log: `calibration_trades.csv` (one row per position, plus the SPY hedge). "
         "Daily book: `calibration_daily.csv`."]
    (rd / "calibration_report.md").write_text("\n".join(R), encoding="utf-8")
    trades.write_csv(rd / "calibration_trades.csv")
    daily.write_csv(rd / "calibration_daily.csv")
    print("\n".join(R[:20]))
    print(f"trade replay matches simulate: ${eq:,.2f}")


if __name__ == "__main__":
    main()
