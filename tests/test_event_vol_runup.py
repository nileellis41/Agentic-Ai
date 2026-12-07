"""Step C run-up: marks, hedge and P&L on hand-built bars."""

from datetime import date, datetime, time

import pytest

from tc.data.alpaca_options import OptBar
from tc.eventvol import runup as ru
from tc.eventvol.costs import CostModel

FREE = CostModel(0.0, 0.0, 0.0)
W0, W1 = time(15, 0), time(16, 0)


def bar(d: date, hh: int, mm: int, px: float, vol: float = 50, n: int = 5) -> OptBar:
    return OptBar(datetime.combine(d, time(hh, mm)), px, px, px, px, vol, n, px)


def test_close_mark_synchronous_and_stale():
    d = date(2024, 3, 1)
    stock = [bar(d, 15, 30, 100), bar(d, 15, 45, 101)]
    call = [bar(d, 15, 30, 3.0)]
    put = [bar(d, 15, 30, 2.0), bar(d, 15, 45, 1.9)]
    m = ru.close_mark(call, put, stock, d, W0, W1, 60)
    assert m == ru.Mark(datetime(2024, 3, 1, 15, 45), 100, 3.0, 2.0)  # latest common bar
    m2 = ru.close_mark([bar(d, 15, 0, 3.0)], put[1:], stock[1:], d, W0, W1, 30)
    assert m2.call is None and m2.put == 1.9  # call print 45 min stale > 30


def test_listed_expiry_needs_a_print_on_entry_day():
    d = date(2024, 3, 1)
    e1, e2 = date(2024, 3, 8), date(2024, 3, 15)
    assert ru.listed_expiry([e1, e2], {e1: [bar(date(2024, 3, 4), 10, 0, 1)],
                                       e2: [bar(d, 10, 0, 1)]}, d) == e2


def test_unhedged_pnl_and_costs():
    e = ru.Mark(datetime(2024, 3, 1, 16), 100, 3.0, 2.0)
    x = ru.Mark(datetime(2024, 3, 8, 16), 100, 3.5, 2.5)
    leg = ru.RunupLeg(100, date(2024, 3, 15), [e, x])
    p = ru.trade_pnl(leg, False, FREE, 500.0, 0.0)  # 1 contract
    assert p.net == pytest.approx(100.0) and p.ret == pytest.approx(0.2)
    p5 = ru.trade_pnl(leg, False, CostModel(0.05, 0.0, 0.0), 500.0, 0.0)
    assert p5.net == pytest.approx(100.0 - 0.05 * 5 * 100 - 0.05 * 6 * 100)


def test_missing_exit_leg_is_no_trade():
    e = ru.Mark(datetime(2024, 3, 1, 16), 100, 3.0, 2.0)
    x = ru.Mark(datetime(2024, 3, 8, 16), 100, None, 2.5)
    assert ru.trade_pnl(ru.RunupLeg(100, date(2024, 3, 15), [e, x]), False, FREE, 500, 0) is None


def test_hedge_offsets_stock_move_for_itm_straddle():
    exp = date(2024, 3, 29)
    e = ru.Mark(datetime(2024, 3, 1, 16), 110, 11.0, 1.2)  # call-heavy: delta > 0
    x = ru.Mark(datetime(2024, 3, 4, 16), 105, 6.8, 2.0)
    h = ru.hedge([e, x], 100, exp, 1.0, 0.0)
    assert h is not None and h.pnl > 0  # short delta gains as the stock falls
    hc = ru.hedge([e, x], 100, exp, 1.0, 10.0)
    assert hc.cost > 0 and hc.pnl == pytest.approx(h.pnl)


def test_atm_delta_near_zero_and_split_check():
    exp = date(2024, 3, 29)
    iv = ru.straddle_iv(4.0, 4.0, 100, 100, exp, datetime(2024, 3, 1, 16))
    assert iv is not None and 0.1 < iv < 1.0
    assert abs(ru.straddle_delta(100, 100, exp, datetime(2024, 3, 1, 16), iv)) < 0.1
    marks = [ru.Mark(datetime(2024, 3, 1, 16), 100, 1, 1), ru.Mark(datetime(2024, 3, 4, 16),
                                                                   10.2, 1, 1)]
    assert ru.split_in_window(marks, 0.25)
