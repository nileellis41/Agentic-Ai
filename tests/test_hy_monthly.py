"""HY's monthly series (sleeves.combined.hy_month, Nile 2026-12-08): weekly weights held from the
trade date, applied to daily returns, compounded by calendar month, labelled at the previous
month-end like every other monthly series."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from tc.experiments.books import DATA, hy_monthly


def _daily(start: date, end: date, hy: float, ust: float, short: float) -> pl.DataFrame:
    days = [start + timedelta(k) for k in range((end - start).days + 1)]
    days = [d for d in days if d.weekday() < 5]
    return pl.DataFrame({"date": days, "hy_r": [hy] * len(days), "ust_r": [ust] * len(days),
                         "short": [short] * len(days)})


def test_hand_computed_months() -> None:
    # trades: Fri 2024-01-26 weight 1.0 (turnover 0.5), Fri 2024-02-02 weight 0.5 (turnover 0.5)
    weekly = pl.DataFrame({"date": [date(2024, 1, 26), date(2024, 2, 2)], "weight": [1.0, 0.5],
                           "turnover": [0.5, 0.5], "net": [1.0, -1.0], "ret": [0.0, 0.0]})
    daily = _daily(date(2024, 1, 1), date(2024, 2, 29), hy=0.01, ust=0.002, short=5.2)
    m = hy_monthly(weekly, daily)
    cash = 5.2 / 100 / 52 / 5  # the week's cash over its 5 holding days
    r1 = 1.0 * 0.01 + 0.0 * 0.002 - cash   # held Mon 01-29 .. Fri 02-02
    r2 = 0.5 * 0.01 + 0.5 * 0.002 - cash   # held Mon 02-05 .. Fri 02-09
    jan = (1 + r1) ** 3 - 1                # 01-29, 01-30, 01-31
    feb = (1 + r1) ** 2 * (1 + r2) ** 5 - 1  # 02-01, 02-02, then 02-05 .. 02-09
    assert m["date"].to_list() == [date(2023, 12, 31), date(2024, 1, 31)]  # previous month-end
    assert m["ret"].to_list() == pytest.approx([jan, feb], abs=1e-15)
    assert m["turnover"].to_list() == [0.5, 0.5]  # charged in the month holding starts


def test_full_hy_month_equals_the_index_month() -> None:
    """Weight 1 every week, no cash: a month's return is the index's return over that month."""
    fri = [date(2024, 1, 5) + timedelta(7 * k) for k in range(8)]
    weekly = pl.DataFrame({"date": fri, "weight": [1.0] * 8, "turnover": [0.0] * 8,
                           "net": [0.0] * 8})
    rng = np.random.default_rng(1)
    daily = _daily(date(2024, 1, 1), date(2024, 3, 31), 0.0, 0.0, 0.0)
    daily = daily.with_columns(pl.Series("hy_r", rng.normal(0, 0.003, daily.height)))
    m = hy_monthly(weekly, daily)
    feb = daily.filter(pl.col("date").dt.month() == 2)
    assert m.filter(pl.col("date") == date(2024, 1, 31))["ret"][0] == pytest.approx(
        float(np.prod(1 + feb["hy_r"].to_numpy()) - 1), abs=1e-15)


@pytest.mark.skipif(not (DATA / "hy" / "daily.parquet").is_file(), reason="no HY daily data")
def test_hy_month_lines_up_with_spy() -> None:
    """100% HY by month correlates with SPY on the same label, not shifted by a month (the
    old decision-date bucketing gave -0.06 same-label and 0.66 shifted)."""
    panel = pl.read_parquet(DATA / "hy" / "panel.parquet")
    weekly = panel.select("date", pl.lit(1.0).alias("weight"), pl.lit(0.0).alias("turnover"),
                          pl.lit(0.0).alias("net"))
    m = hy_monthly(weekly).join(pl.read_parquet(DATA / "combined" / "benchmark.parquet"),
                                on="date")
    x, s = m["ret"].to_numpy(), m["spy"].to_numpy()
    same = np.corrcoef(x, s)[0, 1]
    shifted = np.corrcoef(x[1:], s[:-1])[0, 1]
    assert same > 0.5 and same > shifted + 0.3
