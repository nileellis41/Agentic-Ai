"""Forecast tests: pinball loss and Diebold-Mariano."""

import numpy as np

from tc.eventvol import forecast as fc


def test_pinball_median_is_half_mae():
    y = np.array([1.0, 2.0, 3.0])
    assert fc.pinball(y, np.array([2.0, 2.0, 2.0]), 0.5) == np.mean(np.abs(y - 2.0)) / 2


def test_dm_detects_better_forecast():
    rng = np.random.default_rng(0)
    y = rng.normal(size=400)
    good, bad = np.abs(y - (y + rng.normal(0, 0.1, 400))), np.abs(y - (y + rng.normal(0, 1, 400)))
    stat, p = fc.diebold_mariano(good, bad)
    assert stat < -5 and p < 1e-6
    stat2, p2 = fc.diebold_mariano(good, good + rng.normal(0, 1e-3, 400))
    assert p2 > 0.001 or abs(stat2) < 5
