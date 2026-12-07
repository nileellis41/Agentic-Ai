"""Book v2: exits, stops, targets, extensions, reversals, no look-ahead."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from tc.news.book import (
    BookSettings,
    Position,
    Rule,
    Signal,
    intraday_exit,
    load_book_settings,
    run_book,
)

D = [date(2016, 3, 1) + timedelta(days=i) for i in range(6)]
FLAT = (100.0, 100.0, 100.0, 100.0)


def settings(**kw) -> BookSettings:
    base = load_book_settings(Path("config/news_book.yaml")).model_dump()
    base.update(cost_bp_side_stock=0.0, cost_bp_side_hedge=0.0, stop_slippage_bp=0.0,
                drawdown_brake=0.99, **kw)
    return BookSettings(**base)


def spy_flat() -> dict:
    return {d: FLAT for d in D}


def px_series(bars: list[tuple[float, float, float, float]], sym: str = "AAA") -> dict:
    return {(sym, d): b for d, b in zip(D, bars, strict=False)}


def test_config_loads():
    p = load_book_settings(Path("config/news_book.yaml"))
    assert len(p.fit_signals) * len(p.fit_thresholds) * len(p.fit_hold_days) \
        * len(p.fit_stop_vol_mult) * len(p.fit_take_vol_mult) == 64


def test_hold_exits_at_close_of_last_day():
    bars = [(100, 101, 99, 100), (100, 103, 99, 102), (102, 105, 101, 104), FLAT, FLAT, FLAT]
    sig = {D[0]: [Signal("AAA", 0.8, 0.01)]}
    daily, trades, _ = run_book(D, sig, px_series(bars), spy_flat(),
                                Rule("sentiment", 0.5, 3, None, None), settings())
    t = trades.row(0, named=True)
    assert t["exit_date"] == D[2] and t["exit_reason"] == "expiry" and t["exit_px"] == 104
    assert t["days_held"] == 3
    assert t["pnl_usd_gross"] == pytest.approx(t["notional_usd"] * 0.04)


def test_stop_wins_same_day_tie_and_gap_fills_at_open():
    pos = Position("AAA", 1, 1000.0, D[0], 100.0, 100.0, 98.0, 103.0, 5, 0, 0.8, 0.01)
    assert intraday_exit(pos, (100.0, 104.0, 97.0, 101.0), 1) == ("stop", 98.0)
    assert intraday_exit(pos, (95.0, 96.0, 94.0, 95.0), 1) == ("stop", 95.0)   # gap below stop
    assert intraday_exit(pos, (105.0, 106.0, 104.0, 105.0), 1) == ("take", 105.0)
    assert intraday_exit(pos, (100.0, 103.5, 99.0, 101.0), 1) == ("take", 103.0)
    # entered today: no gap fill, the open is the entry
    assert intraday_exit(pos, (100.0, 101.0, 97.0, 99.0), 0) == ("stop", 98.0)


def test_short_stop_above():
    pos = Position("AAA", -1, -1000.0, D[0], 100.0, 100.0, 102.0, 97.0, 5, 0, -0.8, 0.01)
    assert intraday_exit(pos, (100.0, 102.5, 99.0, 100.0), 1) == ("stop", 102.0)
    assert intraday_exit(pos, (100.0, 101.0, 96.0, 97.5), 1) == ("take", 97.0)


def test_same_direction_signal_extends_without_trading():
    bars = [FLAT] * 6
    sig = {D[0]: [Signal("AAA", 0.8, 0.01)], D[1]: [Signal("AAA", 0.7, 0.01)]}
    _, trades, k = run_book(D, sig, px_series(bars), spy_flat(),
                            Rule("sentiment", 0.5, 2, None, None), settings())
    assert trades.height == 1 and k.extended == 1
    assert trades.row(0, named=True)["exit_date"] == D[2]


def test_opposite_signal_reverses_at_open():
    bars = [(100, 100, 100, 100), (110, 110, 110, 110), FLAT, FLAT, FLAT, FLAT]
    sig = {D[0]: [Signal("AAA", 0.8, 0.01)], D[1]: [Signal("AAA", -0.8, 0.01)]}
    _, trades, k = run_book(D, sig, px_series(bars), spy_flat(),
                            Rule("sentiment", 0.5, 5, None, None), settings())
    first = trades.filter(trades["exit_reason"] == "reverse").row(0, named=True)
    assert k.reversed == 1 and first["exit_px"] == 110 and first["exit_date"] == D[1]
    assert trades.filter(trades["side"] == "short").height == 1


def test_no_lookahead_prices_after_exit_do_not_matter():
    bars = [(100, 101, 99, 100), (100, 101, 99, 101)] + [FLAT] * 4
    later = bars[:2] + [(50, 50, 50, 50)] * 4
    sig = {D[0]: [Signal("AAA", 0.8, 0.01)]}
    r = Rule("sentiment", 0.5, 2, None, None)
    a, _, _ = run_book(D, sig, px_series(bars), spy_flat(), r, settings())
    b, _, _ = run_book(D, sig, px_series(later), spy_flat(), r, settings())
    assert a["equity"][1] == pytest.approx(b["equity"][1])
    assert a["equity"][-1] == pytest.approx(b["equity"][-1])


def test_hedge_removes_market_move():
    bars = [(100, 100, 100, 100), (105, 105, 105, 105)] + [FLAT] * 4
    spy = {d: (100.0, 100.0, 100.0, 100.0) for d in D}
    spy[D[1]] = (105.0, 105.0, 105.0, 105.0)
    sig = {D[0]: [Signal("AAA", 0.8, 0.01)]}
    _, trades, _ = run_book(D, sig, px_series(bars), spy,
                            Rule("sentiment", 0.5, 2, None, None), settings())
    assert trades.row(0, named=True)["pnl_usd_gross"] == pytest.approx(0.0)


def test_costs_charged_on_entry_and_exit():
    sig = {D[0]: [Signal("AAA", 0.8, 0.01)]}
    p = settings()
    p = BookSettings(**{**p.model_dump(), "cost_bp_side_stock": 5.0, "cost_bp_side_hedge": 1.0})
    daily, trades, _ = run_book(D, sig, px_series([FLAT] * 6), spy_flat(),
                                Rule("sentiment", 0.5, 1, None, None), p)
    t = trades.row(0, named=True)
    assert t["cost_usd"] == pytest.approx(abs(t["notional_usd"]) * 12 / 1e4)
    assert daily["equity"][-1] == pytest.approx(p.start_equity_usd - t["cost_usd"])


def test_gross_cap_scales_new_entries():
    sig = {D[0]: [Signal(f"S{i}", 1.0, 0.001) for i in range(30)]}
    px = {(f"S{i}", d): FLAT for i in range(30) for d in D}
    daily, trades, k = run_book(D, sig, px, spy_flat(),
                                Rule("sentiment", 0.5, 3, None, None), settings())
    assert daily["gross"][0] == pytest.approx(1.0)
    assert k.capped_entries == 30
