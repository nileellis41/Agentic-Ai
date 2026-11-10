"""Phase 7 backtest: daily P&L from positions and tradable returns, with costs and metrics."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import polars as pl

from tc.control.gates import require_sealed_holdout

TRADING_DAYS_PER_YEAR = 252


@dataclass(frozen=True)
class BacktestConfig:
    position_unit: float  # capital per unit of position
    per_name_cap: float
    cost_bp_large: float
    cost_bp_small: float


@dataclass(frozen=True)
class BacktestResult:
    sharpe: float | None
    total_return: float
    max_drawdown: float
    turnover: float
    n_trades: int
    n_missing_return: int
    worst_trade: float | None


def weights(df: pl.DataFrame, cfg: BacktestConfig) -> pl.DataFrame:
    return df.with_columns(
        (pl.col("position") * cfg.position_unit)
        .clip(-cfg.per_name_cap, cfg.per_name_cap)
        .alias("weight")
    )


def run_backtest(
    positions: pl.DataFrame,
    trading_days: list[date],
    cfg: BacktestConfig,
    *,
    ret: str = "ret_tradable",
    cost_multiple: float = 1.0,
    unsealed: bool,
) -> BacktestResult:
    """Needs position, decision_ts, `ret`, below_median_cap, holdout, exclude_reason columns.

    Each trade costs both sides. Missing `below_median_cap` raises: the cost tier is not assumed.
    Days with no trade count as flat, so Sharpe is not inflated by event-day sampling.
    """
    require_sealed_holdout(positions, unsealed=unsealed)
    book = positions.filter(pl.col("exclude_reason").is_null() & (pl.col("position") != 0))
    if book["below_median_cap"].null_count():
        raise ValueError("below_median_cap is null for a traded position; no cost tier assumed")
    missing = book[ret].null_count()
    book = weights(book.filter(pl.col(ret).is_not_null()), cfg).with_columns(
        pl.col("decision_ts").dt.date().alias("day"),
        (
            pl.when(pl.col("below_median_cap")).then(cfg.cost_bp_small)
            .otherwise(cfg.cost_bp_large) * cost_multiple * 2 / 1e4
        ).alias("cost"),
    ).with_columns(
        (pl.col("weight") * pl.col(ret) - pl.col("weight").abs() * pl.col("cost")).alias("pnl")
    )
    daily = dict(book.group_by("day").agg(pl.col("pnl").sum()).iter_rows())
    series = [daily.get(d, 0.0) for d in trading_days]
    equity = peak = 0.0
    drawdown = 0.0
    for pnl in series:
        equity += pnl
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    return BacktestResult(
        sharpe=sharpe(series), total_return=sum(series), max_drawdown=drawdown,
        turnover=book["weight"].abs().sum() * 2 if book.height else 0.0, n_trades=book.height,
        n_missing_return=missing, worst_trade=book["pnl"].min() if book.height else None,
    )


def sharpe(series: list[float]) -> float | None:
    if len(series) < 2:
        return None
    mean = sum(series) / len(series)
    std = math.sqrt(sum((x - mean) ** 2 for x in series) / (len(series) - 1))
    return None if std == 0 else mean / std * math.sqrt(TRADING_DAYS_PER_YEAR)


def cost_sensitivity(
    positions: pl.DataFrame, trading_days: list[date], cfg: BacktestConfig, *, unsealed: bool
) -> dict[float, BacktestResult]:
    return {
        m: run_backtest(positions, trading_days, cfg, cost_multiple=m, unsealed=unsealed)
        for m in (0.0, 1.0, 2.0, 3.0)
    }


def sharpe_gap(backtest: float | None, realized: float | None) -> float | None:
    """H4: backtest Sharpe minus realized post-cutoff Sharpe. Compare with and without the gate."""
    return None if backtest is None or realized is None else backtest - realized
