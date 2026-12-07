"""Baselines: hist rule signals, threshold signals, KPIs, train-only fitting."""

from datetime import datetime

import polars as pl
import pytest

from tc.eventvol import baselines as bl
from tc.eventvol.kpis import TradeResult, kpis, max_drawdown


def test_hist_rule_signal():
    df = pl.DataFrame({"implied_move": [0.03, 0.05, 0.08, 0.05],
                       "hist_mean_8": [0.05, 0.05, 0.05, None]})
    assert bl.hist_rule(0.8, 1.4, "hist_mean_8")(df) == [1, 0, -1, 0]


def test_prob_signal_handles_missing():
    assert bl.prob_signal([0.7, 0.2, 0.5, None], 0.6, 0.3) == [1, -1, 0, 0]


def test_max_drawdown():
    assert max_drawdown([10, -5, -10, 20, -30]) == -30
    assert max_drawdown([1, 2, 3]) == 0


def test_kpis_basic():
    t = [TradeResult(datetime(2024, 1, i + 1), "X", 1, r, r * 100)
         for i, r in enumerate([0.5, -0.2, 0.1, -0.4])]
    k = kpis(t, 8)
    assert k["trades"] == 4 and k["share_traded"] == 0.5
    assert k["hit_rate"] == 0.5 and k["mean_ret"] == pytest.approx(0.0)
    assert k["worst"] == -0.4 and k["max_drawdown"] == pytest.approx(-50)


def _panel() -> pl.DataFrame:
    rows = []
    for i in range(40):
        rows.append({"symbol": f"S{i}", "entry_ts": datetime(2024, 1 + i % 12, 2, 16),
                     "year": 2024, "implied_move": 0.04, "hist_mean_8": 0.08 if i % 2 else 0.02,
                     "call_entry": 2.0, "put_entry": 2.0,
                     # cheap-vs-history events pay off when bought, rich ones when sold
                     "call_exit_close": 4.0 if i % 2 else 0.5, "put_exit_close": 1.0 if i % 2
                     else 0.5, "exclude_reason": None})
    return pl.DataFrame(rows)


def test_fit_hist_rule_uses_only_given_rows():
    from tc.eventvol.costs import CostModel

    class _Ev:  # minimal stand-in for EventVolConfig
        class baselines:  # noqa: N801
            class hist_rule:  # noqa: N801
                hist_column = "hist_mean_8"
                k_grid = [0.0, 0.8]
                m_grid = [1.4, 99.0]

        class trading:  # noqa: N801
            premium_per_trade = 1000.0
            fit_min_trades = 5

    f = bl.fit_hist_rule(_panel(), _Ev, "close", CostModel(0.0, 0.0, 0.0))
    assert f.params == {"k": 0.8, "m": 1.4}  # buys cheap, sells rich: both legs of the edge
    assert f.train_trades == 40


def test_deflated_sharpe_penalises_many_trials():
    from tc.eventvol.kpis import deflated_sharpe
    few = deflated_sharpe(0.2, 200, 0.0, 3.0, [0.0, 0.05])
    many = deflated_sharpe(0.2, 200, 0.0, 3.0, [0.0, 0.05, 0.1, -0.1, 0.15, -0.05, 0.12, 0.08] * 30)
    assert few > many and 0 < many < 1
