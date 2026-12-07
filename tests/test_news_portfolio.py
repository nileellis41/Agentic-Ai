"""News-arm portfolio: point-in-time vol, sizing caps, costs, drawdown brake."""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl
import pytest

from tc.news.config import PortfolioSettings
from tc.news.panel import trading_calendar
from tc.news.portfolio import day_weights, ewma_vol, simulate, stats
from tests.test_news_arm import S

P = PortfolioSettings(start_equity_usd=100_000, vol_min_obs=2, max_name_weight=0.10,
                      max_gross=1.0, target_annual_vol=0.10, drawdown_brake=0.10,
                      brake_factor=0.5, min_names_per_day=2, cost_bp_side_stock=5,
                      cost_bp_side_hedge=1, fit_signals=["sentiment"], fit_thresholds=[0.0])


def _days(n: int, start: date = date(2024, 1, 1)) -> list[date]:
    return [start + timedelta(days=i) for i in range(n)]


def test_vol_uses_only_prior_returns_and_resets_after_break() -> None:
    days = _days(5) + _days(3, date(2026, 1, 1))
    closes = [100, 101, 99, 102, 100, 500, 505, 500]
    bars = pl.DataFrame({"symbol": "A", "date": days, "close": [float(c) for c in closes]})
    cal = trading_calendar(pl.DataFrame({"date": days}), S)
    v = ewma_vol(bars, cal, 0.94).sort("date")
    assert v["vol"][0] is None and v["vol"][1] is None  # no prior return yet
    assert v["vol_obs"].to_list() == [0, 0, 1, 2, 3, 0, 0, 1]
    # changing day 3's close must not change the vol known on day 3
    bars2 = bars.with_columns(pl.when(pl.col("date") == days[3]).then(999.0)
                              .otherwise(pl.col("close")).alias("close"))
    v2 = ewma_vol(bars2, cal, 0.94).sort("date")
    assert v2["vol"][3] == pytest.approx(v["vol"][3])


def test_weights_respect_caps_and_sign() -> None:
    day = pl.DataFrame({"symbol": ["A", "B", "C"], "sentiment": [0.9, -0.5, 0.2],
                        "vol": [0.01, 0.02, 0.03]})
    w = day_weights(day, "sentiment", P)
    assert w["A"] > 0 > w["B"] and w["C"] > 0
    assert max(abs(x) for x in w.values()) <= P.max_name_weight + 1e-12
    assert sum(abs(x) for x in w.values()) <= P.max_gross + 1e-12


def test_simulate_costs_and_brake() -> None:
    days = _days(4)
    rows = []
    for d, r in zip(days, [-0.5, -0.5, 0.0, 0.0], strict=True):
        rows += [{"date": d, "symbol": "A", "sentiment": 1.0, "vol": 0.02, "vol_obs": 30,
                  "ret_oc_xs": r},
                 {"date": d, "symbol": "B", "sentiment": -1.0, "vol": 0.02, "vol_obs": 30,
                  "ret_oc_xs": -r}]
    daily, skipped = simulate(pl.DataFrame(rows), "sentiment", 0.0, P)
    assert daily["names"].to_list() == [2, 2, 2, 2]
    assert daily["pnl"][0] == pytest.approx(0.2 * -0.5 - 2 * 0.2 * 5 / 1e4)
    assert daily["braked"].to_list() == [False, True, True, True]  # -10% after day 1
    assert daily["gross"][1] == pytest.approx(0.5 * daily["gross"][0])
    assert skipped == {"below_threshold": 0, "no_vol": 0, "no_return": 0}
    s = stats(daily, P.start_equity_usd)
    assert s["max_drawdown"] < -0.10 and s["days_braked"] == 3


def test_thin_days_stay_in_cash() -> None:
    df = pl.DataFrame({"date": [date(2024, 1, 2)], "symbol": ["A"], "sentiment": [1.0],
                       "vol": [0.02], "vol_obs": [30], "ret_oc_xs": [0.05]})
    daily, _ = simulate(df, "sentiment", 0.0, P)
    assert daily["names"][0] == 0 and daily["equity"][0] == P.start_equity_usd
