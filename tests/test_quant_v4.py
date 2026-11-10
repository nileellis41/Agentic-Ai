"""Quant v4: ranks, ridge, lambda by leave-one-year-out, centring, prior SUE."""

from __future__ import annotations

import random
from datetime import datetime

import polars as pl
import pytest

from tc.backtest.quant_v4 import (
    V4_INPUTS,
    RankMap,
    add_prior_sue,
    choose_lambda,
    quant_v4_signal,
    ridge,
)
from tc.config import Config


def test_rank_map_uses_reference_percentiles() -> None:
    m = RankMap([1.0, 2.0, 3.0, 4.0])
    assert m(0.0) == -0.5 and m(2.0) == pytest.approx(0.0) and m(99.0) == 0.5


def test_ridge_zero_is_ols_and_penalty_shrinks() -> None:
    x = [[float(i)] for i in range(10)]
    y = [2.0 * i + 1.0 for i in range(10)]
    b0, b = ridge(x, y, 0.0)
    assert b0 == pytest.approx(1.0) and b[0] == pytest.approx(2.0)
    _, shrunk = ridge(x, y, 100.0)
    assert 0 < shrunk[0] < 2.0


def _inputs(n: int = 160, seed: int = 0) -> pl.DataFrame:
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        year = 2016 + i % 8  # half in 2016-2019
        x = {c: rng.uniform(-1, 1) for c in V4_INPUTS}
        x["rev_miss"] = float(rng.random() < 0.2)
        rows.append({"accession": f"e{i}", "decision_ts": datetime(year, 5, 1, 9, 30),
                     **x, "ret_reaction": 0.02 * x["sue"] - 0.03 + rng.gauss(0, 0.01)})
    return pl.DataFrame(rows)


def test_signal_is_centred_on_calibration(cfg: Config) -> None:
    df, fit = quant_v4_signal(_inputs(), cfg, "v4")
    cal = df.filter(pl.col("decision_ts").dt.year().is_between(2016, 2019))
    assert cal["signal"].mean() == pytest.approx(0.0, abs=1e-12)
    assert fit.offset < 0  # the -3% mean return is removed, not traded
    assert fit.coefs[V4_INPUTS.index("sue")] > 0


def test_fit_ignores_rows_outside_calibration(cfg: Config) -> None:
    base = _inputs()
    late = pl.col("decision_ts").dt.year() >= 2020
    shocked = base.with_columns(
        pl.when(late).then(pl.col("ret_reaction") * 50).otherwise(pl.col("ret_reaction")),
        pl.when(late).then(pl.col("sue") * 9).otherwise(pl.col("sue")),
    )
    _, a = quant_v4_signal(base, cfg, "v4")
    _, b = quant_v4_signal(shocked, cfg, "v4")
    assert (a.lam, a.intercept, a.offset) == (b.lam, b.intercept, b.offset)
    assert a.coefs == pytest.approx(b.coefs)


def test_missing_input_leaves_signal_null(cfg: Config) -> None:
    df = _inputs().with_columns(
        pl.when(pl.col("accession") == "e7").then(None).otherwise(pl.col("fund_score"))
        .alias("fund_score"))
    out, _ = quant_v4_signal(df, cfg, "v4")
    sig = dict(out.select("accession", "signal").iter_rows())
    assert sig["e7"] is None and sig["e8"] is not None


def test_lambda_is_chosen_inside_calibration_only(cfg: Config) -> None:
    cal = _inputs().filter(pl.col("decision_ts").dt.year().is_between(2016, 2019))
    lam, scores = choose_lambda(cal, V4_INPUTS, [0.0, 1.0, 100.0])
    assert lam in (0.0, 1.0, 100.0) and len(scores) == 3
    with pytest.raises(ValueError, match="two calibration years"):
        choose_lambda(cal.filter(pl.col("decision_ts").dt.year() == 2016), V4_INPUTS, [0.0])


def test_prior_sue_takes_the_previous_recent_release() -> None:
    ev = pl.DataFrame({
        "symbol": ["A", "A", "A", "B"],
        "accession": ["a1", "a2", "a3", "b1"],
        "release_ts": [datetime(2023, 1, 20), datetime(2023, 4, 20), datetime(2024, 1, 20),
                       datetime(2023, 4, 20)],
        "sue": [1.5, -0.5, 2.0, 3.0],
    })
    out = dict(add_prior_sue(ev, 120).select("accession", "prior_sue").iter_rows())
    assert out == {"a1": None, "a2": 1.5, "a3": None, "b1": None}  # a3: gap > 120 days
