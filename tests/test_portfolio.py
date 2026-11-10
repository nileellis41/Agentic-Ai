"""Event portfolio: trade paths, equal weighting, costs, holdout cut."""

from __future__ import annotations

from datetime import date

import pytest

from tc.analysis.event_windows import Series
from tc.analysis.portfolio import Trade, performance, portfolio_returns, trade_path

DAYS = [date(2024, 12, 27), date(2024, 12, 30), date(2024, 12, 31), date(2025, 1, 2)]
STOCK = Series(DAYS, [100.0, 101.0, 102.0, 103.0], [101.0, 102.0, 103.0, 104.0])


def test_path_starts_at_the_open_and_is_signed() -> None:
    path = trade_path(STOCK, Trade("A", DAYS[1], -1), hold=1, last_day=date(2024, 12, 31))
    assert path[0] == (DAYS[1], pytest.approx(-(102 / 101 - 1)))  # open -> close, short
    assert path[1] == (DAYS[2], pytest.approx(-(103 / 102 - 1)))  # close -> close


def test_path_is_cut_before_the_holdout() -> None:
    path = trade_path(STOCK, Trade("A", DAYS[1], 1), hold=5, last_day=date(2024, 12, 31))
    assert [d for d, _ in path] == DAYS[1:3]


def test_equal_weight_costs_and_cash() -> None:
    a = [(DAYS[0], 0.02)]  # one-day trade: entry and exit cost on the same day
    b = [(DAYS[0], -0.01), (DAYS[1], 0.01)]
    out = portfolio_returns([a, b], DAYS[:3], cost_one_way=0.001)
    assert out[DAYS[0]] == pytest.approx(0.5 * (0.02 - 0.002) + 0.5 * (-0.01 - 0.001))
    assert out[DAYS[1]] == pytest.approx(0.01 - 0.001)
    assert out[DAYS[2]] == 0.0  # cash


def test_performance_drawdown_and_invested_share() -> None:
    p = performance({DAYS[0]: 0.10, DAYS[1]: -0.10, DAYS[2]: 0.0})
    assert p.total == pytest.approx(1.1 * 0.9 - 1)
    assert p.max_drawdown == pytest.approx(-0.10)
    assert p.invested_share == pytest.approx(2 / 3)
