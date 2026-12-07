"""Book v4: entry at the close, earnings / momentum exits, expected-date mapping."""

from __future__ import annotations

import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from tc.news.book_v4 import Entry, RunupRule, V4Settings, load_v4, run_v4

sys.path.insert(0, "scripts")
from news_book_v4 import expected_days  # noqa: E402

D = [date(2016, 3, 1) + timedelta(days=i) for i in range(10)]
IDX = {d: i for i, d in enumerate(D)}
FLAT = (100.0, 100.0, 100.0, 100.0)
SPY = {d: FLAT for d in D}


def settings() -> V4Settings:
    base = load_v4(Path("config/news_book_v4.yaml")).model_dump()
    base.update(cost_bp_side_stock=0.0, cost_bp_side_hedge=0.0, stop_slippage_bp=0.0)
    return V4Settings(**base)


def run(bars, earnings="before", exp=5, sma=None):
    px = {("AAA", d): b for d, b in zip(D, bars, strict=False)}
    ent = {D[0]: [Entry("AAA", 0.8, 0.01, exp)]}
    return run_v4(D[:len(bars)], IDX, ent, px, sma or {}, SPY,
                  RunupRule(10, 4.0, 6.0, earnings), settings())


def test_entry_at_close_and_exit_before_expected_earnings():
    bars = [(99, 100, 98, 100.0), (100, 101, 99.5, 101), (101, 102, 100.5, 102),
            (102, 103, 101.5, 103), (103, 104, 102.5, 104), FLAT]
    _, t, _ = run(bars)
    row = t.row(0, named=True)
    # entered at D0 close 100 (the D0 low 98 is before entry and is ignored)
    assert row["entry_px"] == 100.0 and row["exit_reason"] == "earnings"
    assert row["exit_date"] == D[4] and row["exit_px"] == 104


def test_hold_through_earnings_until_momentum_fades():
    bars = [(99, 100, 98, 100.0), (100, 101, 99.5, 101), (101, 102, 100.5, 102),
            (102, 102.5, 100.5, 101)]
    sma = {("AAA", D[3]): 101.5}
    _, t, _ = run(bars, earnings="through", exp=2, sma=sma)
    row = t.row(0, named=True)
    assert row["exit_reason"] == "momentum" and row["exit_date"] == D[3]


def test_stop_from_next_day():
    bars = [(99, 100, 98, 100.0), (99, 99.5, 95.0, 96.0), FLAT]
    _, t, _ = run(bars, earnings="through", exp=9)
    row = t.row(0, named=True)
    assert row["exit_reason"] == "stop" and row["exit_px"] == pytest.approx(96.0)


def test_expected_date_in_gap_is_dropped():
    cal = pl.DataFrame({"idx": [0, 1, 2], "date": [date(2024, 12, 30), date(2024, 12, 31),
                                                    date(2026, 1, 2)],
                        "open_ts": [datetime(2024, 12, 30, 9, 30), datetime(2024, 12, 31, 9, 30),
                                    datetime(2026, 1, 2, 9, 30)]})
    earn = pl.DataFrame({"symbol": ["A", "A"],
                         "acceptance_et": [datetime(2024, 1, 1, 8, 0),  # +364 -> 12-30
                                           datetime(2025, 3, 3, 16, 5)]})   # +364 -> in the gap
    out, dropped = expected_days(earn, cal, settings())
    assert out["exp_idx"].to_list() == [0] and dropped == 1
