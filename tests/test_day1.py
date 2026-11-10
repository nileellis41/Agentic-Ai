"""Day-1 arm rules and trade stats."""

from __future__ import annotations

import polars as pl
import pytest

from tc.analysis.day1 import trade_stats


def _df() -> pl.DataFrame:
    return pl.DataFrame({
        "gap_xs": [0.03, -0.02, 0.01, -0.04, None],
        "agent": [0.5, 0.4, -0.2, -0.6, 0.3],
        "day1_xs": [0.01, -0.01, 0.02, 0.005, 0.03],
    })


def test_follow_the_gap_net_of_costs() -> None:
    s = trade_stats(_df(), "gap", 0.001)
    # long +1%, short -1% -> +1%, long +2%, short +0.5% -> -0.5%; the null gap is skipped
    assert s.trades == 4 and s.events == 4
    assert s.total_net == pytest.approx(0.01 + 0.01 + 0.02 - 0.005 - 4 * 0.001)


def test_agreement_filter_skips_disagreements() -> None:
    s = trade_stats(_df(), "gap_agent", 0.0)
    # agree on rows 0 and 3 only
    assert s.trades == 2 and s.total_net == pytest.approx(0.01 - 0.005)


def test_missing_input_is_skipped_not_traded() -> None:
    df = _df().with_columns(pl.lit(None, pl.Float64).alias("agent"))
    assert trade_stats(df, "agent", 0.0).trades == 0
