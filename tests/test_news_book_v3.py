"""Book v3: exits on take-profit, stop, flat, max hold; cash reserve."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from tc.news.book import Signal
from tc.news.book_v3 import ExitRule, V3Settings, load_v3, run_v3

D = [date(2016, 3, 1) + timedelta(days=i) for i in range(30)]
FLAT = (100.0, 100.0, 100.0, 100.0)
SPY = {d: FLAT for d in D}
RULE = ExitRule("sent_x_mat", 0.65, 2.0, 3.0, 3, 0.5, 20)   # vol 1%: stop 98, take 103


def settings(**kw) -> V3Settings:
    base = load_v3(Path("config/news_book_v3.yaml")).model_dump()
    base.update(cost_bp_side_stock=0.0, cost_bp_side_hedge=0.0, stop_slippage_bp=0.0, **kw)
    return V3Settings(**base)


def run(bars: list, sig_value: float = 0.8, n: int = 30):
    px = {("AAA", d): b for d, b in zip(D[:n], bars, strict=False)}
    px.update({("AAA", d): bars[-1] for d in D[len(bars):n]})
    return run_v3(D[:n], {D[0]: [Signal("AAA", sig_value, 0.01)]}, px,
                  {d: SPY[d] for d in D[:n]}, RULE, settings())


def test_take_profit():
    _, t, _ = run([FLAT, (101, 103.5, 100.5, 103)])
    row = t.row(0, named=True)
    assert row["exit_reason"] == "take" and row["exit_px"] == pytest.approx(103.0)


def test_stop_loss_short():
    _, t, _ = run([FLAT, (101, 102.5, 100.5, 101.5)], sig_value=-0.8)
    row = t.row(0, named=True)
    assert row["exit_reason"] == "stop" and row["exit_px"] == pytest.approx(102.0)


def test_flat_exit_after_flat_days():
    # day 3 close at 100.5: |0.5%| < 0.5 * 1% * sqrt(3) = 0.87% -> flat
    _, t, _ = run([FLAT, (100, 100.6, 99.8, 100.4), (100.4, 100.7, 100.2, 100.5)])
    row = t.row(0, named=True)
    assert row["exit_reason"] == "flat" and row["days_held"] == 3


def test_trending_position_not_flat_until_max_hold():
    # +2.5% stays outside the flat band (0.5 * 1% * sqrt(20) = 2.24%) and below take (103)
    bars = [FLAT, (100, 102.6, 99.9, 102.5)] + [(102.5, 102.9, 102.2, 102.5)] * 28
    _, t, _ = run(bars)
    row = t.row(0, named=True)
    assert row["exit_reason"] == "max_hold" and row["days_held"] == 20


def test_cash_reserve():
    sig = {D[0]: [Signal(f"S{i}", 1.0, 0.001) for i in range(30)]}
    px = {(f"S{i}", d): FLAT for i in range(30) for d in D}
    daily, _, k = run_v3(D, sig, px, SPY, RULE, settings())
    assert daily["gross"][0] == pytest.approx(0.5)
    assert daily["cash_usd"][0] == pytest.approx(50_000)
    assert k.capped_entries == 30
