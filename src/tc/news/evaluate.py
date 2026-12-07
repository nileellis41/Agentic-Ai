"""News-arm evaluation: daily cross-sectional IC and a sign book, by period. Pure polars."""

from __future__ import annotations

import math

import polars as pl

TRADING_DAYS = 252


def period_of(year: pl.Expr, periods: dict[str, tuple[int, int]]) -> pl.Expr:
    expr = pl.lit(None, dtype=pl.String)
    for name, (lo, hi) in reversed(list(periods.items())):
        expr = pl.when(year.is_between(lo, hi)).then(pl.lit(name)).otherwise(expr)
    return expr


def daily_ic(df: pl.DataFrame, score: str, ret: str, min_names: int) -> pl.DataFrame:
    """Spearman IC across names, one row per day with at least `min_names` complete rows."""
    rows = df.select("date", score, ret).drop_nulls()
    return (rows.group_by("date")
            .agg(n=pl.len(), ic=pl.corr(score, ret, method="spearman"),
                 v=pl.col(score).n_unique())
            .filter((pl.col("n") >= min_names) & (pl.col("v") > 1) & pl.col("ic").is_not_nan())
            .drop("v").sort("date"))


def sign_book(df: pl.DataFrame, score: str, ret: str, cost_bp_side: float) -> pl.DataFrame:
    """Per day: equal-weight mean of sign(score) * ret over names with score != 0, minus one
    round trip of costs."""
    rows = df.select("date", score, ret).drop_nulls().filter(pl.col(score) != 0)
    return (rows.group_by("date")
            .agg(n=pl.len(), gross=(pl.col(score).sign() * pl.col(ret)).mean(),
                 hit=((pl.col(score).sign() * pl.col(ret)) > 0).mean())
            .with_columns(net=pl.col("gross") - 2 * cost_bp_side / 1e4).sort("date"))


def _t(mean: float | None, sd: float | None, n: int) -> float | None:
    if mean is None or not sd or n < 2 or math.isnan(sd):
        return None
    return mean / sd * math.sqrt(n)


def summarize_ic(daily: pl.DataFrame, by: str) -> pl.DataFrame:
    g = daily.group_by(by).agg(days=pl.len(), names_per_day=pl.col("n").mean(),
                               mean_ic=pl.col("ic").mean(), sd=pl.col("ic").std(),
                               share_pos=(pl.col("ic") > 0).mean())
    return g.with_columns(t=pl.struct("mean_ic", "sd", "days").map_elements(
        lambda r: _t(r["mean_ic"], r["sd"], r["days"]), return_dtype=pl.Float64)
    ).drop("sd").sort(by)


def summarize_book(book: pl.DataFrame, by: str) -> pl.DataFrame:
    g = book.group_by(by).agg(days=pl.len(), names_per_day=pl.col("n").mean(),
                              gross_bp=pl.col("gross").mean() * 1e4,
                              net_bp=pl.col("net").mean() * 1e4, sd=pl.col("net").std(),
                              hit=pl.col("hit").mean())
    return g.with_columns(
        t=pl.struct("net_bp", "sd", "days").map_elements(
            lambda r: _t(r["net_bp"] / 1e4, r["sd"], r["days"]), return_dtype=pl.Float64),
        sharpe=(pl.col("net_bp") / 1e4 / pl.col("sd") * math.sqrt(TRADING_DAYS)),
    ).drop("sd").sort(by)
