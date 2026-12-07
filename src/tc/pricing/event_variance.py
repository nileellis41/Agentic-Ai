"""Event variance stripped from the IV term structure.

Total implied variance to expiry i is V_i = sigma_i^2 * T_i (calendar years). It splits into a
diffusive part, d per trading session, and one event jump J^2 for every expiry after the event:

    V_i = d * n_i + J^2   (n_i = sessions from entry to expiry i, event session excluded)

The event session's own diffusion is folded into J^2. Estimators:
- two_expiry (Dubinsky-Johannes): T2, T3 both after the event give d = (V3 - V2)/(n3 - n2).
- with_pre_event (the spec's formula): T1 before the event gives d = V1 / n1.
- realized: d from realized daily variance over a clean pre-event window.
A negative J^2 is clipped to 0 and flagged.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

EXPECTED_ABS_NORMAL = math.sqrt(2.0 / math.pi)


@dataclass(frozen=True)
class EventVar:
    jump_var: float  # J^2 (clipped at 0)
    diff_var_per_day: float  # d
    clipped: bool
    method: str

    @property
    def jump_vol(self) -> float:
        return math.sqrt(self.jump_var)

    @property
    def implied_abs_move(self) -> float:
        """E|move| for a normal jump with variance J^2."""
        return self.jump_vol * EXPECTED_ABS_NORMAL


def _finish(v_after: float, n_after: int, d: float, method: str) -> EventVar:
    j2 = v_after - d * n_after
    return EventVar(max(j2, 0.0), d, j2 < 0, method)


def two_expiry(sig2: float, t2: float, n2: int, sig3: float, t3: float, n3: int) -> EventVar:
    if n3 <= n2:
        raise ValueError("T3 must have more diffusive sessions than T2")
    v2, v3 = sig2 * sig2 * t2, sig3 * sig3 * t3
    d = (v3 - v2) / (n3 - n2)
    if d < 0:  # inverted beyond the event: no usable diffusive estimate, keep J from T2 alone
        return EventVar(max(v2, 0.0), 0.0, True, "two_expiry")
    return _finish(v2, n2, d, "two_expiry")


def with_pre_event(sig1: float, t1: float, n1: int, sig2: float, t2: float, n2: int) -> EventVar:
    if n1 <= 0:
        raise ValueError("T1 needs at least one session")
    d = sig1 * sig1 * t1 / n1
    return _finish(sig2 * sig2 * t2, n2, d, "with_pre_event")


def realized(sig2: float, t2: float, n2: int, daily_var: float) -> EventVar:
    return _finish(sig2 * sig2 * t2, n2, daily_var, "realized")
