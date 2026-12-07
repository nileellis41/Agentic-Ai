"""Structures: samples, intrinsic at expiry, defined max loss, realized P&L with costs."""

import numpy as np
import pytest

from tc.eventvol import structures as stx
from tc.eventvol.costs import CostModel

FREE = CostModel(0.0, 0.0, 0.0)


def _leg(k, right, qty, px, exit_close, expires=True):
    return stx.Leg("T2", k, right, qty, px, None, exit_close, expires, 0.0, 0)


def test_samples_hit_quantiles_and_are_monotone():
    x = stx.abs_move_samples(0.01, 0.02, 0.04, 0.06, 0.09)
    assert np.all(np.diff(x) > 0)
    assert x[49] == pytest.approx(0.04, abs=0.002)  # p = 0.495
    assert x[-1] > 0.09  # exponential tail beyond q90


def test_intrinsic_at_expiry():
    leg = _leg(100, "put", 1, 3.0, None)
    v = stx.leg_value_at_exit(leg, np.array([90.0, 110.0]), 1e-4)
    assert list(v) == [10.0, 0.0]


def test_iron_fly_max_loss_and_realized():
    st = stx.Structure("short_ifly_1.0", (
        _leg(100, "call", -1, 3.0, 8.0), _leg(100, "put", -1, 3.0, 0.0),
        _leg(105, "call", 1, 1.0, 3.0), _leg(95, "put", 1, 1.0, 0.0)), True)
    assert st.debit() == pytest.approx(-4.0)
    assert stx.defined_max_loss(st) == pytest.approx(100.0)  # (5 - 4) x 100
    assert stx.realized_pnl(st, "close", FREE) == pytest.approx(-100.0)  # (4 - 5) x 100


def test_value_short_straddle_positive_when_moves_small():
    st = stx.Structure("short_straddle", (_leg(100, "call", -1, 5.0, None),
                                          _leg(100, "put", -1, 5.0, None)), True)
    small = stx.abs_move_samples(0.002, 0.005, 0.01, 0.015, 0.02)
    v = stx.value(st, 100.0, small, 1e-4, FREE)
    assert v.ev > 0 and v.risk > 0
    big = stx.abs_move_samples(0.03, 0.06, 0.1, 0.14, 0.2)
    assert stx.value(st, 100.0, big, 1e-4, FREE).ev < 0


def test_realized_none_when_leg_unpriced():
    st = stx.Structure("long_straddle", (_leg(100, "call", 1, 5.0, 7.0),
                                         _leg(100, "put", 1, 5.0, None)), False)
    assert stx.realized_pnl(st, "close", FREE) is None
