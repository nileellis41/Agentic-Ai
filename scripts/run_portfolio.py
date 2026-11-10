"""Confident-only portfolio vs the equal-weight basket of the same companies. No LLM calls.

    uv run --env-file .env python scripts/run_portfolio.py

Signals: the LLM agent's saved 2024 scores (fixed thresholds from config) and quant v4 on all
years (tails from calibration-window quantiles). Entry at the decision-day open. Writes
reports/portfolio.md. Nothing reads into the holdout year.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import polars as pl

from tc.analysis.day1 import agent_scores
from tc.analysis.event_windows import Series
from tc.analysis.portfolio import (
    Perf,
    Trade,
    basket_returns,
    performance,
    portfolio_returns,
    trade_path,
)
from tc.backtest.quant_v2 import load_features
from tc.backtest.quant_v4 import quant_v4_signal, v3_inputs
from tc.config import Config, startup
from tc.control.pipeline import load_events
from tc.data.store import read_dataset
from tc.events.build import in_window


def _p(v: float | None) -> str:
    return "n/a" if v is None else f"{v:+.1%}"


def perf_row(label: str, trades: int | str, p: Perf) -> str:
    sharpe = "n/a" if p.sharpe is None else f"{p.sharpe:+.2f}"
    return (f"| {label} | {trades} | {_p(p.total)} | {_p(p.ann_return)} | {p.ann_vol:.1%} "
            f"| {sharpe} | {_p(p.max_drawdown)} | {p.invested_share:.0%} |")


HEAD = ["| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown "
        "| Days invested |", "|---|---|---|---|---|---|---|---|"]


def run_book(trades: list[Trade], series: dict[str, Series], days: list[date], hold: int,
             cost: float) -> tuple[Perf, list[tuple[int, list[tuple[date, float]]]]]:
    last = days[-1]
    sided = [(t.side, trade_path(series[t.symbol], t, hold, last))
             for t in trades if t.symbol in series]
    sided = [(side, p) for side, p in sided if p and p[0][0] >= days[0]]
    daily = portfolio_returns([p for _, p in sided], days, cost)
    return performance(daily), sided


def trade_alpha(trades: list[tuple[int, list[tuple[date, float]]]],
                basket: dict[date, float], cost: float) -> tuple[float | None, float | None]:
    """Mean net trade return, and mean net return of the trade hedged with the basket:
    a long is compared with holding the basket, a short with shorting it, same days."""
    if not trades:
        return None, None
    nets, alphas = [], []
    for side, p in trades:
        r, b = 1.0, 1.0
        for d, x in p:
            r *= 1 + x  # x is already signed by side
            b *= 1 + basket.get(d, 0.0)
        net = r - 1 - 2 * cost
        nets.append(net)
        alphas.append(net - side * (b - 1))
    return sum(nets) / len(nets), sum(alphas) / len(alphas)


def section(title: str, books: dict[str, list[Trade]], series: dict[str, Series],
            spy: Series, days: list[date], cfg: Config) -> list[str]:
    cost = cfg.costs_bp.large_cap / 1e4
    basket = basket_returns({s: v for s, v in series.items()}, days)
    spy_daily = basket_returns({"SPY": spy}, days)
    lines = [f"### {title}", "", f"{days[0]} to {days[-1]}, {len(days)} trading days.", ""]
    for hold in cfg.portfolio.hold_days:
        primary = " (primary)" if hold == cfg.portfolio.primary_hold_days else ""
        lines += [f"Hold: open of day 0 to close of day {hold}{primary}.", "", *HEAD]
        lines.append(perf_row("Equal-weight basket of the companies (buy and hold)", "-",
                              performance(basket)))
        lines.append(perf_row("SPY", "-", performance(spy_daily)))
        alpha_lines = []
        for name, trades in books.items():
            p, paths = run_book(trades, series, days, hold, cost)
            lines.append(perf_row(name, len(paths), p))
            net, alpha = trade_alpha(paths, basket, cost)
            alpha_lines.append(f"| {name} | {len(paths)} | {_p(net)} | {_p(alpha)} |")
        lines += ["", "| Per trade | Trades | Mean net return "
                  "| Hedged vs basket, same days |",
                  "|---|---|---|---|", *alpha_lines, ""]
    return lines


def trades_from(df: pl.DataFrame, side: pl.Expr) -> list[Trade]:
    rows = df.with_columns(side.alias("_side")).filter(pl.col("_side") != 0)
    return [Trade(s, d.date(), int(x)) for s, d, x in
            rows.select("symbol", "decision_ts", "_side").iter_rows()]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    args = p.parse_args()
    cfg, _ = startup(args.config)
    pc = cfg.portfolio
    events = load_events(cfg).filter(~pl.col("holdout") & pl.col("exclude_reason").is_null())
    prices = read_dataset(cfg.paths.data_dir, "prices")
    if prices is None:
        raise FileNotFoundError("no prices dataset")
    prices = prices.filter(pl.col("date").dt.year() < cfg.holdout_year)  # rule 2
    symbols = sorted(events["symbol"].unique().to_list())
    series = {s: Series.from_frame(prices.filter(pl.col("symbol") == s)) for s in symbols}
    spy = Series.from_frame(prices.filter(pl.col("symbol") == cfg.universe.benchmark))

    def days_in(years: list[int]) -> list[date]:
        return [d for d in spy.dates if d.year in years]

    lines = ["# Confident-only portfolio vs the companies' basket", "",
             "Rules set in config before any result (portfolio section). Entry at the "
             "decision-day open; the overnight gap is not tradable. Equal weight across open "
             f"positions, cash otherwise. Costs {cfg.costs_bp.large_cap:g} bp each way. "
             "Benchmark: equal-weight basket of the same 13 companies, rebalanced daily, fully "
             "invested; and SPY. The event portfolio is in cash most days, so compare Sharpe "
             "and the per-trade 'hedged vs basket' column, not only total return.", ""]

    # LLM agent, 2024
    path = cfg.paths.reports_dir / "agentic_arm_2024_unmasked_runs.jsonl"
    if path.exists():
        ag = events.join(agent_scores(path, "unmasked", with_confidence=True), on="accession")
        conf = pl.col("agent_conf") >= pc.agent_min_confidence
        big = pl.col("agent").abs() >= pc.agent_min_abs_score
        confident = pl.when(conf & big).then(pl.col("agent").sign()).otherwise(0)
        books = {
            "Agent, confident only (long and short)": trades_from(ag, confident),
            "Agent, confident longs only": trades_from(
                ag, pl.when(conf & (pl.col("agent") >= pc.agent_min_abs_score)).then(1)
                .otherwise(0)),
            "Agent, every event (sign of score)": trades_from(ag, pl.col("agent").sign()),
        }
        n_conf = ag.filter(conf & big).height
        lines += ["## LLM agent, 2024", "",
                  f"Confident = |score| >= {pc.agent_min_abs_score} and model confidence >= "
                  f"{pc.agent_min_confidence}: {n_conf} of {ag.height} events. 2024 is likely "
                  "before the model's training cutoff: an upper bound.", "",
                  *section("Agent books", books, series, spy, days_in([2024]), cfg)]

    # Quant v4, all years
    v4, _ = quant_v4_signal(v3_inputs(events, load_features(cfg, events), cfg), cfg, "v4")
    cal = in_window(v4, cfg)["signal"].drop_nulls()
    lo, hi = cal.quantile(pc.quant_tail_quantile), cal.quantile(1 - pc.quant_tail_quantile)
    tails = (pl.when(pl.col("signal") >= hi).then(1).when(pl.col("signal") <= lo).then(-1)
             .otherwise(0))
    q = v4.drop_nulls("signal")
    books_q = {"Quant v4, confident tails (long and short)": trades_from(q, tails),
               "Quant v4, top tail longs only": trades_from(
                   q, pl.when(pl.col("signal") >= hi).then(1).otherwise(0)),
               "Quant v4, every event (sign)": trades_from(q, pl.col("signal").sign())}
    w = cfg.calibration_window
    assert w is not None
    lines += ["## Quant v4, all years", "",
              f"Tails: signal >= {hi:+.4f} (long) or <= {lo:+.4f} (short), the "
              f"{pc.quant_tail_quantile:.0%} quantiles of calibration-window predictions.", ""]
    for label, years in (("Calibration years 2016-19 (in-sample)",
                          list(range(w.start.year, w.end.year + 1))),
                         ("Test years 2020-24", list(range(w.end.year + 1, 2025))),
                         ("2024 only (compare with the agent)", [2024])):
        lines += section(label, books_q, series, spy, days_in(years), cfg)
    out = cfg.paths.reports_dir / "portfolio.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
