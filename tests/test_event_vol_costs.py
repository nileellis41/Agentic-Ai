"""Cost model: charged on entry and on exit, symmetric for long and short."""

import pytest

from tc.eventvol.costs import CostModel, StraddleTrade, contracts_for_premium, straddle_pnl

FREE = CostModel(0.0, 0.0, 0.0)


def test_zero_cost_pnl():
    t = StraddleTrade(1, 1, 3.0, 2.0, 6.0, 0.5)
    assert straddle_pnl(t, FREE)[0] == pytest.approx(150.0)
    assert straddle_pnl(StraddleTrade(-1, 1, 3.0, 2.0, 6.0, 0.5), FREE)[0] == pytest.approx(-150)


def test_haircut_hits_entry_and_exit():
    cm = CostModel(0.05, 0.0, 0.0)
    t = StraddleTrade(1, 1, 3.0, 2.0, 3.0, 2.0)  # flat prices: loss is pure cost
    net, _ = straddle_pnl(t, cm)
    # entry pays 5% of 5.00, exit gives up 5% of 5.00 -> 0.50 per share x 100
    assert net == pytest.approx(-50.0)
    short_net, _ = straddle_pnl(StraddleTrade(-1, 1, 3.0, 2.0, 3.0, 2.0), cm)
    assert short_net == pytest.approx(-50.0)


def test_commission_four_legs_and_min_tick():
    cm = CostModel(0.0, 0.01, 0.65)
    net, _ = straddle_pnl(StraddleTrade(1, 2, 1.0, 1.0, 1.0, 1.0), cm)
    assert net == pytest.approx(-(4 * 0.01 * 100 * 2) - 4 * 0.65 * 2)


def test_sale_never_negative_and_sizing():
    cm = CostModel(0.10, 0.05, 0.0)
    assert cm.fill(0.02, -1) == 0.0
    assert contracts_for_premium(500, 3.0, 2.0) == pytest.approx(1.0)
