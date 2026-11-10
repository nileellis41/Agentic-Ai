"""How stocks move around earnings: returns in event-time windows, raw and market-adjusted.

Daily bars only, so the finest split is the overnight gap (close before -> decision-day open)
and the decision day itself (open -> close). Day 0 is the decision day.

Market adjustment, two ways: minus SPY over the same window, and minus beta x SPY, with beta
from the 250 trading days ending the day before the decision (point-in-time).

Holdout (rule 2): a window that ends in the holdout year is null and counted, never read.
"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from datetime import date

import polars as pl

# name -> ((day, field) start, (day, field) end), days relative to the decision day
WINDOWS: dict[str, tuple[tuple[int, str], tuple[int, str]]] = {
    "gap": ((-1, "close"), (0, "open")),
    "day0": ((0, "open"), (0, "close")),
    "day1": ((0, "close"), (1, "close")),
    "d2_5": ((1, "close"), (5, "close")),
    "d6_20": ((5, "close"), (20, "close")),
    "d21_60": ((20, "close"), (60, "close")),
}
# trading days each window spans, for per-day volatility (the gap counts as one)
WINDOW_DAYS = {"gap": 1, "day0": 1, "day1": 1, "d2_5": 4, "d6_20": 15, "d21_60": 40}
BETA_DAYS = 250
MIN_BETA_DAYS = 120


@dataclass(frozen=True)
class Series:
    """One symbol's bars by trading day, sorted."""

    dates: list[date]
    open: list[float | None]
    close: list[float | None]

    @classmethod
    def from_frame(cls, df: pl.DataFrame) -> Series:
        df = df.sort("date")
        return cls(df["date"].to_list(), df["open"].to_list(), df["close"].to_list())

    def index(self, day: date) -> int | None:
        i = bisect_left(self.dates, day)
        return i if i < len(self.dates) and self.dates[i] == day else None

    def value(self, i: int, field: str) -> float | None:
        if not 0 <= i < len(self.dates):
            return None
        return (self.open if field == "open" else self.close)[i]


def _ret(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None or a == 0 else b / a - 1.0


def beta(stock: Series, spy: Series, i: int) -> float | None:
    """OLS beta of daily close-to-close returns over the BETA_DAYS ending at day i-1."""
    xs, ys = [], []
    for j in range(max(1, i - BETA_DAYS), i):
        d = stock.dates[j]
        k = spy.index(d)
        if k is None or k == 0:
            continue
        r = _ret(stock.close[j - 1], stock.close[j])
        m = _ret(spy.close[k - 1], spy.close[k])
        if r is not None and m is not None:
            xs.append(m)
            ys.append(r)
    if len(xs) < MIN_BETA_DAYS:
        return None
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    return None if sxx == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, ys,
                                                                          strict=True)) / sxx


def event_windows(
    stock: Series, spy: Series, decision_day: date, holdout_year: int
) -> dict[str, float | None] | None:
    """Raw, minus-SPY and minus-beta-SPY return per window. None if the day is not a bar."""
    i = stock.index(decision_day)
    if i is None:
        return None
    b = beta(stock, spy, i)
    out: dict[str, float | None] = {"beta": b}
    for name, ((da, fa), (db, fb)) in WINDOWS.items():
        ia, ib = i + da, i + db
        end_day = stock.dates[ib] if 0 <= ib < len(stock.dates) else None
        if end_day is None or end_day.year >= holdout_year:
            out.update({f"{name}_raw": None, f"{name}_spy": None, f"{name}_xs": None,
                        f"{name}_xb": None})
            continue
        r = _ret(stock.value(ia, fa), stock.value(ib, fb))
        ka, kb = spy.index(stock.dates[ia]), spy.index(end_day)
        m = None if ka is None or kb is None else _ret(spy.value(ka, fa), spy.value(kb, fb))
        out[f"{name}_raw"] = r
        out[f"{name}_spy"] = m
        out[f"{name}_xs"] = None if r is None or m is None else r - m
        out[f"{name}_xb"] = None if r is None or m is None or b is None else r - b * m
    return out


def build_window_table(
    events: pl.DataFrame, prices: pl.DataFrame, benchmark: str, holdout_year: int
) -> pl.DataFrame:
    """One row per event with every window. Events in the holdout year are never passed in."""
    if (events["decision_ts"].dt.year() >= holdout_year).any():
        raise ValueError("holdout-year events must be filtered out before this step")
    spy = Series.from_frame(prices.filter(pl.col("symbol") == benchmark))
    series = {s: Series.from_frame(g) for (s,), g in prices.group_by(["symbol"])}
    rows = []
    for e in events.select("symbol", "accession", "decision_ts").iter_rows(named=True):
        st = series.get(e["symbol"])
        w = None if st is None else event_windows(st, spy, e["decision_ts"].date(),
                                                  holdout_year)
        rows.append({"accession": e["accession"], **(w or {})})
    cols = ["beta", *(f"{n}_{k}" for n in WINDOWS for k in ("raw", "spy", "xs", "xb"))]
    return pl.DataFrame(rows, schema={"accession": pl.String, **dict.fromkeys(cols,
                                                                                pl.Float64)})
