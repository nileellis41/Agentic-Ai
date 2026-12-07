"""Daily symbol x trading-day panel for the news arm. Pure functions, no I/O.

Point in time (rule 1): a story counts for trading day d only if it was created AND last
updated strictly before d's decision time (09:00 ET), and after the previous trading day's
decision time. After a break in the calendar (the sealed 2025) the window is the prior 24 h.
Returns that would span a break are null. No holdout-year row ever leaves `build_panel`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time, timedelta

import polars as pl

from tc.news.config import PanelSettings

OPEN_ET = time(9, 30)
_TICK = timedelta(microseconds=1)
BREAK_WINDOW = timedelta(hours=24)


class HoldoutLeakError(RuntimeError):
    pass


@dataclass
class StoryCounts:
    """Why stories did not reach the panel (rule 6: counted, never silently dropped)."""

    other_source: int = 0
    tagged_pairs: int = 0
    off_universe: int = 0
    roundup: int = 0
    edited_after_decision: int = 0
    outside_calendar: int = 0
    holdout_year: int = 0
    assigned: int = 0

    def as_dict(self) -> dict[str, int]:
        return dict(self.__dict__)


def trading_calendar(benchmark_bars: pl.DataFrame, s: PanelSettings) -> pl.DataFrame:
    """date, idx, decision_ts, open_ts, window_start, break_before (from the benchmark's days)."""
    cal = benchmark_bars.select("date").unique().sort("date").with_row_index("idx")
    gap = (pl.col("date") - pl.col("date").shift(1)).dt.total_days()
    cal = cal.with_columns(
        idx=pl.col("idx").cast(pl.Int64),
        decision_ts=pl.col("date").dt.combine(s.decision_time_et),
        open_ts=pl.col("date").dt.combine(OPEN_ET),
        break_before=gap.is_null() | (gap > s.max_calendar_gap_days),
    )
    return cal.with_columns(
        window_start=pl.when(pl.col("break_before"))
        .then(pl.col("decision_ts") - BREAK_WINDOW)
        .otherwise(pl.col("decision_ts").shift(1)))


def canonical_symbols(stories: pl.DataFrame, aliases: dict[str, list[str]]) -> pl.DataFrame:
    """Map alias tickers (FB -> META) to the config ticker, dedupe, recount n_symbols."""
    to_canon = {a: canon for canon, alist in aliases.items() for a in alist}
    if not to_canon:
        return stories
    return stories.with_columns(
        symbols=pl.col("symbols").list.eval(pl.element().replace(to_canon)).list.unique()
        .list.sort()).with_columns(n_symbols=pl.col("symbols").list.len())


def assign_stories(stories: pl.DataFrame, universe: list[str], cal: pl.DataFrame,
                   s: PanelSettings, holdout_year: int,
                   aliases: dict[str, list[str]] | None = None,
                   sources: list[str] | None = None) -> tuple[pl.DataFrame, StoryCounts]:
    """One row per (symbol, date, story) that is usable at that day's decision time.
    `sources` None keeps every source; otherwise other sources are dropped and counted."""
    counts = StoryCounts()
    stories = stories.unique("id")
    if sources is not None:
        kept = stories.filter(pl.col("source").is_in(sources))
        counts.other_source = stories.height - kept.height
        stories = kept
    stories = canonical_symbols(stories, aliases or {})
    pairs = stories.explode("symbols").rename({"symbols": "symbol"}).drop_nulls("symbol")
    counts.tagged_pairs = pairs.height
    in_uni = pairs.filter(pl.col("symbol").is_in(universe))
    counts.off_universe = pairs.height - in_uni.height
    single = in_uni.filter(pl.col("n_symbols") <= s.max_symbols_per_story)
    counts.roundup = in_uni.height - single.height
    sealed = single.filter(pl.col("created_at_et").dt.year() == holdout_year)
    counts.holdout_year = sealed.height
    single = single.filter(pl.col("created_at_et").dt.year() != holdout_year)
    # first decision time strictly after creation
    keyed = single.with_columns(_key=pl.col("created_at_et") + _TICK).sort("_key")
    joined = keyed.join_asof(
        cal.select("date", "decision_ts", "window_start").sort("decision_ts"),
        left_on="_key", right_on="decision_ts", strategy="forward",
    ).drop("_key")
    inside = joined.filter(pl.col("date").is_not_null()
                           & (pl.col("created_at_et") >= pl.col("window_start")))
    counts.outside_calendar = joined.height - inside.height
    fresh = inside.filter(pl.col("updated_at_et") < pl.col("decision_ts"))
    counts.edited_after_decision = inside.height - fresh.height
    counts.assigned = fresh.height
    return fresh.sort("symbol", "date", "created_at_et"), counts


def daily_returns(bars: pl.DataFrame, benchmark: str, cal: pl.DataFrame) -> pl.DataFrame:
    """ret_oc (open->close d), ret_gap (close d-1 -> open d), ret_next (close d -> close d+1),
    each also minus the benchmark's (`*_xs`). Null when the neighbour day is missing or a
    calendar break lies between."""
    b = bars.join(cal.select("date", "idx", "break_before"), on="date", how="inner")
    prev = b.select("symbol", idx=pl.col("idx") + 1, prev_close=pl.col("close"))
    nxt = b.select("symbol", idx=pl.col("idx") - 1, next_close=pl.col("close"),
                   next_break=pl.col("break_before"))
    r = (b.join(prev, on=["symbol", "idx"], how="left")
         .join(nxt, on=["symbol", "idx"], how="left")
         .with_columns(
             ret_oc=pl.col("close") / pl.col("open") - 1,
             ret_gap=pl.when(~pl.col("break_before"))
             .then(pl.col("open") / pl.col("prev_close") - 1),
             ret_next=pl.when(~pl.col("next_break").fill_null(True))
             .then(pl.col("next_close") / pl.col("close") - 1),
         ).select("symbol", "date", "idx", "open", "close", "ret_oc", "ret_gap", "ret_next"))
    bench = r.filter(pl.col("symbol") == benchmark).select(
        "date", *[pl.col(c).alias(f"{c}_bm") for c in ("ret_oc", "ret_gap", "ret_next")])
    return (r.filter(pl.col("symbol") != benchmark).join(bench, on="date", how="left")
            .with_columns(*[(pl.col(c) - pl.col(f"{c}_bm")).alias(f"{c}_xs")
                            for c in ("ret_oc", "ret_gap", "ret_next")])
            .drop("ret_oc_bm", "ret_gap_bm", "ret_next_bm"))


def earnings_days(earnings: pl.DataFrame, cal: pl.DataFrame, s: PanelSettings,
                  holdout_year: int) -> pl.DataFrame:
    """(symbol, date) pairs inside the exclusion window around each item 2.02 filing.
    r = the first session whose open is strictly after acceptance."""
    lo, hi = s.earnings_exclusion
    e = (earnings.filter(pl.col("acceptance_et").dt.year() != holdout_year)
         .with_columns(_key=pl.col("acceptance_et") + _TICK).sort("_key")
         .join_asof(cal.select("idx", "open_ts").sort("open_ts"), left_on="_key",
                    right_on="open_ts", strategy="forward")
         .drop_nulls("idx"))
    offsets = pl.DataFrame({"off": list(range(lo, hi + 1))}, schema={"off": pl.Int64})
    hit = (e.select("symbol", "idx").join(offsets, how="cross")
           .select("symbol", idx=pl.col("idx") + pl.col("off")))
    return (hit.join(cal.select("idx", "date"), on="idx", how="inner")
            .select("symbol", "date").unique())


def build_panel(bars: pl.DataFrame, stories: pl.DataFrame, earnings: pl.DataFrame,
                universe: list[str], benchmark: str, s: PanelSettings, holdout_year: int,
                aliases: dict[str, list[str]] | None = None,
                sources: list[str] | None = None
                ) -> tuple[pl.DataFrame, pl.DataFrame, StoryCounts]:
    """(panel, assigned stories, counts). Panel: one row per symbol x trading day from
    s.start, with returns, n_stories and the earnings flag. Holdout rows never appear."""
    universe = [u for u in universe if u not in s.drop_symbols]
    cal = trading_calendar(bars.filter(pl.col("symbol") == benchmark), s)
    assigned, counts = assign_stories(stories, universe, cal, s, holdout_year, aliases,
                                      sources)
    rets = daily_returns(bars.filter(pl.col("symbol").is_in([*universe, benchmark])),
                         benchmark, cal)
    n = assigned.group_by("symbol", "date").agg(n_stories=pl.len())
    earn = earnings_days(earnings, cal, s, holdout_year).with_columns(earnings_window=True)
    panel = (rets.filter(pl.col("date") >= s.start)
             .join(n, on=["symbol", "date"], how="left")
             .join(earn, on=["symbol", "date"], how="left")
             .with_columns(n_stories=pl.col("n_stories").fill_null(0),
                           earnings_window=pl.col("earnings_window").fill_null(False))
             .sort("date", "symbol"))
    assert_no_holdout(panel, holdout_year)
    assigned = assigned.filter(pl.col("date") >= s.start)
    assert_no_holdout(assigned, holdout_year)
    return panel, assigned, counts


def assert_no_holdout(df: pl.DataFrame, holdout_year: int) -> None:
    if df.filter(pl.col("date").dt.year() == holdout_year).height:
        raise HoldoutLeakError(f"rows dated {holdout_year} reached the news panel")
