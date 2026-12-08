"""Bond excess returns from yields and the equal-DV01 ladder (US rates, intl bonds)."""

from __future__ import annotations

import numpy as np
import pytest

from tc.data.rates import dv01_ladder_weights, excess_returns, par_mod_duration


def test_par_duration_matches_known_values() -> None:
    # 10Y par bond at 4%: modified duration about 8.18
    assert par_mod_duration(np.array([4.0]), 10)[0] == pytest.approx(8.176, abs=0.01)
    assert par_mod_duration(np.array([0.0]), 5)[0] == pytest.approx(5.0)


def test_excess_return_is_minus_duration_times_change_plus_carry() -> None:
    r = excess_returns(np.array([4.0, 4.10]), 10, np.array([1.0, 1.0]))
    assert r[0] == pytest.approx(-8.176 * 0.001 + 0.01 / 252, abs=1e-5)


def test_equal_dv01_ladder_overweights_short_tenors() -> None:
    tenors = {"2Y": 2, "5Y": 5, "10Y": 10, "30Y": 30}
    w = dv01_ladder_weights({"2Y": 4.0, "5Y": 4.0, "10Y": 4.0, "30Y": 4.0}, tenors)
    assert sum(w.values()) == pytest.approx(1.0)
    dv01 = {k: w[k] * par_mod_duration(np.array([4.0]), t)[0] for k, t in tenors.items()}
    assert max(dv01.values()) == pytest.approx(min(dv01.values()))  # equal DV01
    assert w["2Y"] > w["30Y"]
