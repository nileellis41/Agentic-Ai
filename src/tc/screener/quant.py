"""Stage 1 price and volume indicators, point-in-time.

Every indicator is computed at the close of session t from bars up to and including t, then
assigned to the next session d, whose 09:00 decision it feeds (rule 1: nothing from session d
itself). Rolling windows never span a calendar break (the sealed 2025): each run of sessions
between breaks is its own segment, so a window that needs more sessions than the segment has
stays null and the criterion counts as missing, never as a pass.
"""

from __future__ import annotations

import polars as pl

from tc.screener.config import Stage1Settings

FEATURES = [
    "close_t", "ema_fast", "sma_a", "sma_b", "sma_c", "sma_c_prev", "avg_dollar_vol",
    "avg_share_vol", "atr_short", "atr_long", "atr_pct", "atr_ratio", "ret_short", "ret_long",
    "spy_ret_short", "spy_ret_long", "rs_score", "rs_percentile", "high_52w", "low_52w",
    "updown_ratio", "pocket_pivot_recent", "extension_atr",
]


def segments(cal: pl.DataFrame) -> pl.DataFrame:
    """date, seg, prev_date: prev_date is the previous session in the same segment, else null."""
    c = cal.sort("date").select("date", "break_before")
    return c.with_columns(seg=pl.col("break_before").cast(pl.Int64).cum_sum()).with_columns(
        prev_date=pl.when(pl.col("break_before")).then(None)
        .otherwise(pl.col("date").shift(1))).select("date", "seg", "prev_date")


def _per_symbol(bars: pl.DataFrame, s: Stage1Settings) -> pl.DataFrame:
    """Indicators at the close of each session, within (symbol, seg)."""
    g = ["symbol", "seg"]
    pc = pl.col("close").shift(1).over(g)
    up, down = pl.col("close") > pc, pl.col("close") < pc
    tr = pl.max_horizontal(pl.col("high") - pl.col("low"), (pl.col("high") - pc).abs(),
                           (pl.col("low") - pc).abs())
    a, b, c = s.sma
    vol = pl.col("volume")
    down_vol = pl.when(down).then(vol).otherwise(0.0)
    b1 = bars.sort("symbol", "date").with_columns(
        tr=tr, up=up, down=down,
        max_down_prior=down_vol.shift(1).rolling_max(s.pocket_pivot_lookback).over(g))
    b2 = b1.with_columns(
        close_t=pl.col("close"),
        ema_fast=pl.col("close").ewm_mean(span=s.ema_fast, adjust=False,
                                          min_samples=s.ema_fast).over(g),
        sma_a=pl.col("close").rolling_mean(a).over(g),
        sma_b=pl.col("close").rolling_mean(b).over(g),
        sma_c=pl.col("close").rolling_mean(c).over(g),
        avg_dollar_vol=(pl.col("close") * vol).rolling_mean(s.liq_days).over(g),
        avg_share_vol=vol.rolling_mean(s.liq_days).over(g),
        atr_short=pl.col("tr").rolling_mean(s.atr_short).over(g),
        atr_long=pl.col("tr").rolling_mean(s.atr_long).over(g),
        ret_short=(pl.col("close") / pl.col("close").shift(s.rs_short_days) - 1).over(g),
        ret_long=(pl.col("close") / pl.col("close").shift(s.rs_long_days) - 1).over(g),
        high_52w=pl.col("high").rolling_max(s.range_days).over(g),
        low_52w=pl.col("low").rolling_min(s.range_days).over(g),
        up_vol=pl.when(pl.col("up")).then(vol).otherwise(0.0)
        .rolling_sum(s.updown_days).over(g),
        down_vol=down_vol.rolling_sum(s.updown_days).over(g),
        pocket=(pl.col("up") & (vol > pl.col("max_down_prior"))).cast(pl.Int8),
    )
    sma_ext = {a: "sma_a", b: "sma_b", c: "sma_c"}[s.extension_ref_sma]
    return b2.with_columns(
        sma_c_prev=pl.col("sma_c").shift(s.sma_slope_days).over(g),
        atr_pct=pl.col("atr_long") / pl.col("close") * 100,
        atr_ratio=pl.col("atr_short") / pl.col("atr_long"),
        updown_ratio=pl.when(pl.col("down_vol") > 0)
        .then(pl.col("up_vol") / pl.col("down_vol")),
        pocket_pivot_recent=pl.col("pocket").rolling_max(s.pocket_pivot_window).over(g) == 1,
        extension_atr=(pl.col("close") - pl.col(sma_ext)) / pl.col("atr_long"),
    )


def indicators(bars: pl.DataFrame, cal: pl.DataFrame, benchmark: str,
               s: Stage1Settings) -> pl.DataFrame:
    """symbol, date (the DECISION session), and every indicator as of the previous close."""
    seg = segments(cal)
    b = bars.join(seg.select("date", "seg"), on="date", how="inner")
    t = _per_symbol(b, s)
    spy = t.filter(pl.col("symbol") == benchmark).select(
        "date", spy_ret_short="ret_short", spy_ret_long="ret_long")
    names = t.filter(pl.col("symbol") != benchmark).join(spy, on="date", how="left")
    names = names.with_columns(rs_score=(pl.col("ret_short") + pl.col("ret_long")) / 2)
    ranked = names.filter(pl.col("rs_score").is_not_null()).with_columns(
        rs_percentile=pl.col("rs_score").rank("max").over("date")
        / pl.len().over("date") * 100).select("symbol", "date", "rs_percentile")
    names = names.join(ranked, on=["symbol", "date"], how="left")
    asof = names.select("symbol", pl.col("date").alias("asof_date"), *FEATURES[:-1],
                        "extension_atr")
    return (seg.filter(pl.col("prev_date").is_not_null())
            .select("date", "prev_date")
            .join(asof, left_on="prev_date", right_on="asof_date", how="inner")
            .drop("prev_date"))


def stage1_price_checks(df: pl.DataFrame, s: Stage1Settings) -> pl.DataFrame:
    """Boolean criteria; null where an input is missing (counted as missing, never a pass)."""
    return df.with_columns(
        c_trend=(pl.col("close_t") > pl.col("ema_fast")) & (pl.col("ema_fast") > pl.col("sma_a"))
        & (pl.col("sma_a") > pl.col("sma_b")) & (pl.col("sma_b") > pl.col("sma_c"))
        & (pl.col("sma_c") > pl.col("sma_c_prev")),
        c_liquidity=(pl.col("avg_dollar_vol") >= s.min_avg_dollar_volume)
        | (pl.col("avg_share_vol") >= s.min_avg_share_volume),
        c_atr_band=pl.col("atr_pct").is_between(s.atr_pct_min, s.atr_pct_max),
        c_vcp=pl.col("atr_short") < pl.col("atr_long"),
        c_rs=(pl.col("ret_short") > pl.col("spy_ret_short"))
        & (pl.col("ret_long") > pl.col("spy_ret_long"))
        & (pl.col("rs_percentile") >= s.min_rs_percentile),
        c_range=(pl.col("close_t") >= (1 - s.max_below_52w_high) * pl.col("high_52w"))
        & (pl.col("close_t") >= (1 + s.min_above_52w_low) * pl.col("low_52w")),
        c_updown=pl.col("updown_ratio") >= s.min_updown_ratio,
        c_pocket_pivot=pl.col("pocket_pivot_recent"),
        vcp_tag=pl.when(pl.col("atr_ratio") < s.vcp_tight_ratio).then(pl.lit("TIGHT"))
        .when(pl.col("atr_ratio") < 1).then(pl.lit("CONTRACTING"))
        .when(pl.col("atr_ratio").is_not_null()).then(pl.lit("NONE")),
    )
