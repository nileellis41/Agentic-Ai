"""Pricing: IV round trip, parity forward, event variance on synthetic data with a known jump."""

import math

import pytest

from tc.pricing import black76 as b
from tc.pricing import event_variance as ev
from tc.pricing.forward import continuous_rate, interp_rate, parity_forward


@pytest.mark.parametrize("right", ["call", "put"])
@pytest.mark.parametrize("k", [80.0, 95.0, 100.0, 105.0, 120.0])
@pytest.mark.parametrize("t", [2 / 365, 9 / 365, 45 / 365])
@pytest.mark.parametrize("sigma", [0.12, 0.35, 1.2])
def test_iv_round_trip(right, k, t, sigma):
    f, df = 100.0, math.exp(-0.045 * t)
    px = b.price(right, f, k, t, sigma, df)
    intrinsic = df * (max(f - k, 0.0) if right == "call" else max(k - f, 0.0))
    if px - intrinsic < 1e-6:  # no time value (deep ITM/OTM at tiny T): vol is unidentified
        return
    iv = b.implied_vol(right, px, f, k, t, df)
    assert abs(b.price(right, f, k, t, iv, df) - px) < 1e-6
    assert abs(iv - sigma) < 1e-4


def test_straddle_iv_round_trip():
    f, k, t, sig, df = 101.3, 100.0, 7 / 365, 0.55, 0.999
    px = b.price("call", f, k, t, sig, df) + b.price("put", f, k, t, sig, df)
    assert abs(b.straddle_implied_vol(px, f, k, t, df) - sig) < 1e-6


def test_iv_rejects_arbitrage():
    with pytest.raises(b.IvError):
        b.implied_vol("call", 0.5, 110.0, 100.0, 0.1, 1.0)  # below intrinsic 10
    with pytest.raises(b.IvError):
        b.implied_vol("put", 120.0, 100.0, 100.0, 0.1, 1.0)  # above strike


def test_parity_forward_recovers_forward():
    f, k, t, sig, df = 203.7, 200.0, 20 / 365, 0.3, math.exp(-0.05 * 20 / 365)
    c, p = b.price("call", f, k, t, sig, df), b.price("put", f, k, t, sig, df)
    assert abs(parity_forward(c, p, k, df) - f) < 1e-9


def test_rates():
    assert abs(continuous_rate(5.0) - math.log(1.05)) < 1e-12
    assert interp_rate(10, 0.04, 0.05) == 0.04
    assert interp_rate(120, 0.04, 0.05) == 0.05
    assert abs(interp_rate(60.5, 0.04, 0.05) - 0.045) < 1e-12


# Synthetic market: daily diffusive vol 1.5%, one event jump with sd 6%.
D = 0.015**2
J2 = 0.06**2


def _iv(n_sessions: int, cal_days: int, jump: bool = True) -> tuple[float, float]:
    t = cal_days / 365
    v = D * n_sessions + (J2 if jump else 0.0)
    return math.sqrt(v / t), t


def test_two_expiry_recovers_jump():
    s2, t2 = _iv(3, 4)
    s3, t3 = _iv(8, 11)
    e = ev.two_expiry(s2, t2, 3, s3, t3, 8)
    assert abs(e.jump_var - J2) < 1e-12 and abs(e.diff_var_per_day - D) < 1e-12
    assert not e.clipped
    assert abs(e.implied_abs_move - 0.06 * math.sqrt(2 / math.pi)) < 1e-12


def test_pre_event_formula_recovers_jump():
    s1, t1 = _iv(2, 2, jump=False)
    s2, t2 = _iv(5, 7)
    e = ev.with_pre_event(s1, t1, 2, s2, t2, 5)
    assert abs(e.jump_var - J2) < 1e-12


def test_realized_recovers_jump_and_clips():
    s2, t2 = _iv(4, 6)
    assert abs(ev.realized(s2, t2, 4, D).jump_var - J2) < 1e-12
    clipped = ev.realized(s2, t2, 4, D * 100)  # absurd diffusive estimate
    assert clipped.clipped and clipped.jump_var == 0.0


def test_two_expiry_inverted_term_structure_flags():
    e = ev.two_expiry(1.0, 4 / 365, 3, 0.2, 11 / 365, 8)  # V3 < V2
    assert e.clipped and e.diff_var_per_day == 0.0
