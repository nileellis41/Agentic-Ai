"""SPY-relative 60-trading-day outcome builder for text_features (synthetic prices only; the
builder is not run on any result)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import polars as pl
import pytest

import decisions
from tc.analysis.text_outcomes import SealedYearError, forward_excess

EXIT_OPEN = "open of the 60th trading day after entry"


def _prices(start: date, n: int, sym: str, step: float) -> list[dict]:
    days = [start + timedelta(days=i) for i in range(n)]
    return [{"symbol": sym, "date": d, "open": 100 + step * i, "close": 101 + step * i}
            for i, d in enumerate(days)]


def _events(d: date) -> pl.DataFrame:
    return pl.DataFrame({"event_id": ["e1"], "ticker": ["ACME"],
                         "decision_ts": [datetime.combine(d, datetime.min.time()).replace(
                             hour=9, minute=30)]})


def test_exit_rule_is_pending() -> None:
    px = pl.DataFrame(_prices(date(2020, 1, 1), 80, "SPY", 0.0))
    with pytest.raises(decisions.DecisionPending, match="outcome_exit"):
        forward_excess(_events(date(2020, 1, 1)), px)


def test_excess_return_open_to_open(register) -> None:  # noqa: ANN001
    register.set({"llm_roles.text_features.outcome_exit": EXIT_OPEN})
    px = pl.DataFrame(_prices(date(2020, 1, 1), 80, "SPY", 0.0)
                      + _prices(date(2020, 1, 1), 80, "ACME", 1.0))
    out = forward_excess(_events(date(2020, 1, 1)), px)
    assert out["status"][0] == "ok"
    assert out["fwd_ret_60d"][0] == pytest.approx(160 / 100 - 1 - 0.0)  # SPY flat


def test_sealed_year_windows_and_rows(register) -> None:  # noqa: ANN001
    register.set({"llm_roles.text_features.outcome_exit": EXIT_OPEN})
    late = [r for r in _prices(date(2024, 11, 1), 61, "SPY", 0.0) if r["date"].year == 2024]
    late += _prices(date(2026, 1, 2), 80, "SPY", 0.0)
    out = forward_excess(_events(date(2024, 12, 2)), pl.DataFrame(late))
    assert out["status"][0] == "window_in_sealed_year" and out["fwd_ret_60d"][0] is None
    with pytest.raises(SealedYearError):
        forward_excess(_events(date(2024, 12, 2)),
                       pl.DataFrame(_prices(date(2025, 1, 2), 5, "SPY", 0.0)))


def test_missing_price_is_counted(register) -> None:  # noqa: ANN001
    register.set({"llm_roles.text_features.outcome_exit": EXIT_OPEN})
    px = pl.DataFrame(_prices(date(2020, 1, 1), 80, "SPY", 0.0))  # no ACME rows
    assert forward_excess(_events(date(2020, 1, 1)), px)["status"][0] == "missing_price"
