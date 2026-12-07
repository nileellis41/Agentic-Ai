"""Trade optimization rules: entries, exits, hedge, sizing, costs."""

from __future__ import annotations

from datetime import date

import pytest

from tc.analysis.trade_opt import (
    Bars,
    Call,
    Entry,
    daily_book,
    exit_fade,
    exit_fixed,
    exit_stops,
    exit_trailing,
    gap_agrees,
    legs,
    make_trade,
    size_notional,
    trade_net,
    underreacted,
)

D = [date(2024, 3, d) for d in (4, 5, 6, 7, 8)]


def bars(o, h, lo, c) -> Bars:
    return Bars(D[: len(o)], list(o), list(h), list(lo), list(c))


FLAT = bars([100] * 5, [101] * 5, [99] * 5, [100] * 5)


def test_baseline_open_to_day1_close() -> None:
    b = bars([100, 102, 0, 0, 0], [110] * 5, [90] * 5, [101, 104, 0, 0, 0])
    e = Entry(0, "open")
    path = legs(b, e, 1, exit_fixed(b, e, 1, last=4))
    assert path == [(D[0], pytest.approx(0.01)), (D[1], pytest.approx(104 / 101 - 1))]


def test_close_entry_starts_next_day() -> None:
    b = bars([100, 102, 0, 0, 0], [110] * 5, [90] * 5, [101, 104, 0, 0, 0])
    e = Entry(0, "close")
    path = legs(b, e, -1, exit_fixed(b, e, 1, last=4))
    assert path == [(D[1], pytest.approx(-(104 / 101 - 1)))]


def test_price_entry_first_leg_to_close() -> None:
    e = Entry(0, "price", 95.0)
    path = legs(FLAT, e, 1, exit_fixed(FLAT, e, 0, last=4))
    assert path == [(D[0], pytest.approx(100 / 95 - 1))]


def test_fixed_exit_is_cut_at_last_day() -> None:
    assert exit_fixed(FLAT, Entry(0, "open"), 20, last=2) == (2, 100)


def test_stop_fills_at_level_and_gap_fills_at_open() -> None:
    # long, entry 100, dvol 1% -> stop 98, target 103
    b = bars([100, 99, 0], [101, 99.5, 0], [97, 98.5, 0], [99, 99, 0])
    assert exit_stops(b, Entry(0, "open"), 1, 0.01, 2, 3, 5, last=2) == (0, pytest.approx(98))
    b = bars([100, 96, 0], [101, 97, 0], [99, 95, 0], [100, 96, 0])
    assert exit_stops(b, Entry(0, "open"), 1, 0.01, 2, 3, 5, last=2) == (1, 96)


def test_stop_wins_when_both_levels_touch() -> None:
    b = bars([100], [104], [97], [100])
    assert exit_stops(b, Entry(0, "open"), 1, 0.01, 2, 3, 5, last=0)[1] == pytest.approx(98)


def test_short_target() -> None:
    b = bars([100, 99], [100.5, 99], [99.5, 96], [100, 97])
    assert exit_stops(b, Entry(0, "open"), -1, 0.01, 2, 3, 5, last=1) == (1, pytest.approx(97))


def test_trailing_follows_best_close() -> None:
    # long, dvol 1%, trail 2 vols: best close 110 -> level 107.8
    b = bars([100, 105, 109, 0], [106, 111, 109, 0], [99, 104, 107, 0], [105, 110, 108, 0])
    assert exit_trailing(b, Entry(0, "open"), 1, 0.01, 2, 10, last=3) == (2, pytest.approx(107.8))


def test_fade_exits_early_unless_up() -> None:
    down = bars([100] * 5, [101] * 5, [98] * 5, [100, 99, 120, 120, 120])
    assert exit_fade(down, Entry(0, "open"), 1, 1, 4, last=4) == (1, 99)
    up = bars([100] * 5, [101] * 5, [98] * 5, [100, 101, 120, 120, 125])
    assert exit_fade(up, Entry(0, "open"), 1, 1, 4, last=4) == (4, 125)


def test_filters() -> None:
    c = Call("A", D[0], 1, daily_vol=0.02, gap_xs=0.01)
    assert gap_agrees(c) and underreacted(c, 1.0)
    assert not underreacted(Call("A", D[0], 1, 0.02, gap_xs=0.03), 1.0)
    assert underreacted(Call("A", D[0], 1, 0.02, gap_xs=-0.05), 1.0)  # gap against the call
    assert not gap_agrees(Call("A", D[0], -1, 0.02, gap_xs=0.01))


def test_sizing_caps_at_one() -> None:
    assert size_notional(Call("A", D[0], 1, 0.03, conviction=0.3), 0.015, 0.3) == 0.5
    assert size_notional(Call("A", D[0], 1, 0.01, conviction=0.6), 0.015, 0.3) == 1.0


def test_hedge_and_costs() -> None:
    stock = bars([100, 0], [0, 0], [0, 0], [102, 0])
    spy = bars([400, 0], [0, 0], [0, 0], [404, 0])
    call = Call("A", D[0], 1, 0.01)
    e = Entry(0, "open")
    t = make_trade(call, stock, e, exit_fixed(stock, e, 0, last=1), spy=spy)
    assert t is not None
    assert trade_net(t, 0.0005, 0.0001) == pytest.approx(0.02 - 0.01 - 0.001 - 0.0002)
    book = daily_book([t], D[:2], 0.0005, 0.0001)
    assert book[D[0]] == pytest.approx(0.02 - 0.01 - 0.001 - 0.0002)
    assert book[D[1]] == 0.0


def test_book_splits_capital_by_notional_without_leverage() -> None:
    a = make_trade(Call("A", D[0], 1, 0.01), FLAT, Entry(0, "price", 98.0),
                   (0, 100.0), notional=0.5)
    assert a is not None
    out = daily_book([a], D[:1], 0.0)
    assert out[D[0]] == pytest.approx(0.5 * (100 / 98 - 1))  # half invested, half cash
