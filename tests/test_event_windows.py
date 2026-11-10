"""Event-time windows: returns, market adjustment, holdout seal."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import polars as pl
import pytest

from tc.analysis.event_windows import Series, build_window_table, event_windows


def _series(start: date, n: int, step: float) -> Series:
    days = [start + timedelta(days=i) for i in range(n)]
    closes = [100.0 * (1 + step) ** i for i in range(n)]
    return Series(days, [c * 0.99 for c in closes], closes)


def test_gap_and_day0_from_open_and_close() -> None:
    stock = Series([date(2024, 1, 1), date(2024, 1, 2)], [100.0, 110.0], [100.0, 121.0])
    spy = Series([date(2024, 1, 1), date(2024, 1, 2)], [100.0, 100.0], [100.0, 100.0])
    w = event_windows(stock, spy, date(2024, 1, 2), holdout_year=2025)
    assert w is not None
    assert w["gap_raw"] == pytest.approx(0.10) and w["gap_xs"] == pytest.approx(0.10)
    assert w["day0_raw"] == pytest.approx(0.10)
    assert w["day1_raw"] is None  # no day after: null, not filled


def test_window_reaching_into_holdout_is_null() -> None:
    stock = _series(date(2024, 12, 1), 90, 0.001)
    spy = _series(date(2024, 12, 1), 90, 0.0005)
    w = event_windows(stock, spy, date(2024, 12, 20), holdout_year=2025)
    assert w is not None and w["gap_raw"] is not None
    assert w["d21_60_raw"] is None and w["d21_60_xs"] is None


def test_holdout_events_are_refused() -> None:
    ev = pl.DataFrame({"symbol": ["A"], "accession": ["x"],
                       "decision_ts": [datetime(2025, 1, 30, 9, 30)]})
    prices = pl.DataFrame({"symbol": ["SPY"], "date": [date(2025, 1, 30)], "open": [1.0],
                           "close": [1.0]})
    with pytest.raises(ValueError, match="holdout"):
        build_window_table(ev, prices, "SPY", 2025)
