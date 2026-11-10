"""Live settlement: the three proposal return windows for a scored release, minus SPY.

Same definitions as the backtest's `event_returns` (proposal, Return windows):
  reaction  close of the session before the decision day -> open of the decision day
  tradable  open of the decision day -> close of the decision day
  drift     close of the decision day -> close of the 5th session after it
A window settles only when every bar it needs is present; a missing bar leaves it open, never
filled.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from tc.events.build import DRIFT_DAYS, Bar, _excess, _ret
from tc.live.score import LiveCalendar

WINDOWS = ("ret_reaction", "ret_tradable", "ret_drift")


def window_days(decision_day: date, cal: LiveCalendar) -> dict[str, tuple[tuple[date, str],
                                                                          tuple[date, str]]]:
    """window -> ((start day, field), (end day, field))."""
    prev, d5 = cal.prev_session(decision_day), cal.add_sessions(decision_day, DRIFT_DAYS)
    return {
        "ret_reaction": ((prev, "close"), (decision_day, "open")),
        "ret_tradable": ((decision_day, "open"), (decision_day, "close")),
        "ret_drift": ((decision_day, "close"), (d5, "close")),
    }


def settle_windows(
    decision_day: date, cal: LiveCalendar, bars: dict[date, Bar], spy: dict[date, Bar],
    skip: set[str],
) -> list[dict[str, Any]]:
    """One record per window that can settle now and is not in `skip`, with the prices used."""
    out = []
    for window, ((d_a, f_a), (d_b, f_b)) in window_days(decision_day, cal).items():
        if window in skip:
            continue
        prices = {
            "stock_start": getattr(bars.get(d_a), f_a, None),
            "stock_end": getattr(bars.get(d_b), f_b, None),
            "spy_start": getattr(spy.get(d_a), f_a, None),
            "spy_end": getattr(spy.get(d_b), f_b, None),
        }
        if any(v is None for v in prices.values()):
            continue
        value = _excess(_ret(prices["stock_end"], prices["stock_start"]),
                        _ret(prices["spy_end"], prices["spy_start"]))
        out.append({"window": window, "value": value, "start": f"{d_a} {f_a}",
                    "end": f"{d_b} {f_b}", **prices})
    return out
