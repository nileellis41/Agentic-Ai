"""Quant v4 (no LLM): v3's information, fit the careful way. v1 to v3 stay unchanged.

Changes from v3, all fit on calibration_window rows only (rule 9):
1. Target: fit on ret_reaction, the return every report scores against.
2. Centre: subtract the mean calibration prediction, so long and short split fairly.
3. Fewer numbers: the beat/miss cases merge into one `rev_miss` flag, and coefficients are
   ridge-shrunk; the penalty is picked by leave-one-year-out error inside the window.
4. Ranks: each continuous input becomes its percentile in the calibration distribution,
   minus 0.5. Calibration percentiles, not same-period ranks, so no later event leaks in.
v4+ adds three inputs named in the proposal or process map: prior 20-day return, mean size
of past reactions, and the previous quarter's SUE. Missing inputs drop the row from the fit
and leave the event's signal null; nothing is imputed.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import timedelta
from statistics import mean

import polars as pl

from tc.backtest.quant_v2 import quant_signal
from tc.config import Config, QuantV4Config
from tc.events.build import in_window

TARGET = "ret_reaction"
FLAGS = ("rev_miss",)
V4_INPUTS = ("sue", "rev_surprise", "rev_miss", "fund_score", "ana_net_rev")
V4_PLUS_INPUTS = (*V4_INPUTS, "prior_20d_ret", "trailing_abs_reaction", "prior_sue")
INPUTS = {"v4": V4_INPUTS, "v4+": V4_PLUS_INPUTS}


@dataclass(frozen=True)
class V4Fit:
    inputs: tuple[str, ...]
    lam: float
    intercept: float
    coefs: tuple[float, ...]
    offset: float  # mean calibration prediction, subtracted from every signal
    n_fit: int
    cv: tuple[tuple[float, float], ...]  # (lambda, leave-one-year-out MSE)


def add_prior_sue(events: pl.DataFrame, max_days: int) -> pl.DataFrame:
    """The previous release's SUE for the same symbol, if that release was within `max_days`.
    Uses the full event table (excluded rows included): their SUE was public at release."""
    ordered = events.sort("symbol", "release_ts").with_columns(
        pl.col("sue").shift(1).over("symbol").alias("_prev_sue"),
        pl.col("release_ts").shift(1).over("symbol").alias("_prev_ts"),
    )
    recent = (pl.col("release_ts") - pl.col("_prev_ts")) <= timedelta(days=max_days)
    return ordered.with_columns(
        pl.when(recent).then(pl.col("_prev_sue")).alias("prior_sue")
    ).drop("_prev_sue", "_prev_ts")


def v3_inputs(events: pl.DataFrame, features: pl.DataFrame, cfg: Config) -> pl.DataFrame:
    """v3's fundamentals score and analyst revisions, plus the merged flag and prior SUE."""
    v3, _ = quant_signal(events, features, cfg, "v3")
    flag = pl.col("revenue_actual") <= pl.col("revenue_estimated")
    known = pl.col("revenue_actual").is_not_null() & pl.col("revenue_estimated").is_not_null()
    with_prior = add_prior_sue(events, cfg.quant_v4.prior_surprise_max_days)
    return v3.drop("signal").with_columns(
        pl.when(known).then(flag.cast(pl.Float64)).alias("rev_miss")
    ).join(with_prior.select("accession", "prior_sue"), on="accession", how="left")


class RankMap:
    """Percentile in a reference sample, minus 0.5: values in [-0.5, 0.5]."""

    def __init__(self, values: list[float]) -> None:
        if not values:
            raise ValueError("rank map needs reference values")
        self._ref = sorted(values)

    def __call__(self, x: float) -> float:
        return bisect_right(self._ref, x) / len(self._ref) - 0.5


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting. Singular raises."""
    k = len(b)
    a, b = [r[:] for r in a], b[:]
    for col in range(k):
        piv = max(range(col, k), key=lambda i: abs(a[i][col]))
        if abs(a[piv][col]) < 1e-12:
            raise ValueError(f"singular system at column {col}")
        a[col], a[piv], b[col], b[piv] = a[piv], a[col], b[piv], b[col]
        for i in range(col + 1, k):
            f = a[i][col] / a[col][col]
            a[i] = [x - f * p for x, p in zip(a[i], a[col], strict=True)]
            b[i] -= f * b[col]
    out = [0.0] * k
    for i in range(k - 1, -1, -1):
        out[i] = (b[i] - sum(a[i][j] * out[j] for j in range(i + 1, k))) / a[i][i]
    return out


def ridge(x: list[list[float]], y: list[float], lam: float) -> tuple[float, list[float]]:
    """Ridge with an unpenalized intercept: centre, solve (X'X + lam I) b = X'y."""
    k = len(x[0])
    xm = [mean(r[j] for r in x) for j in range(k)]
    ym = mean(y)
    xc = [[r[j] - xm[j] for j in range(k)] for r in x]
    yc = [v - ym for v in y]
    a = [[sum(r[i] * r[j] for r in xc) + (lam if i == j else 0.0) for j in range(k)]
         for i in range(k)]
    b = [sum(r[i] * v for r, v in zip(xc, yc, strict=True)) for i in range(k)]
    coefs = _solve(a, b)
    return ym - sum(c * m for c, m in zip(coefs, xm, strict=True)), coefs


def _design(rows: pl.DataFrame, inputs: tuple[str, ...],
            maps: dict[str, RankMap]) -> list[list[float]]:
    return [[r[c] if c in FLAGS else maps[c](r[c]) for c in inputs]
            for r in rows.select(inputs).iter_rows(named=True)]


def _maps(rows: pl.DataFrame, inputs: tuple[str, ...]) -> dict[str, RankMap]:
    return {c: RankMap(rows[c].to_list()) for c in inputs if c not in FLAGS}


def _fit_once(train: pl.DataFrame, inputs: tuple[str, ...],
              lam: float) -> tuple[dict[str, RankMap], float, list[float]]:
    maps = _maps(train, inputs)
    b0, b = ridge(_design(train, inputs, maps), train[TARGET].to_list(), lam)
    return maps, b0, b


def _predict(rows: pl.DataFrame, inputs: tuple[str, ...], maps: dict[str, RankMap],
             b0: float, b: list[float]) -> list[float]:
    return [b0 + sum(c * v for c, v in zip(b, r, strict=True))
            for r in _design(rows, inputs, maps)]


def choose_lambda(cal: pl.DataFrame, inputs: tuple[str, ...],
                  lambdas: list[float]) -> tuple[float, list[tuple[float, float]]]:
    """Leave-one-year-out inside the calibration window. Rank maps are refit per fold."""
    years = sorted(cal["decision_ts"].dt.year().unique().to_list())
    if len(years) < 2:
        raise ValueError("leave-one-year-out needs at least two calibration years")
    scores = []
    for lam in lambdas:
        errors: list[float] = []
        for yr in years:
            train = cal.filter(pl.col("decision_ts").dt.year() != yr)
            test = cal.filter(pl.col("decision_ts").dt.year() == yr)
            maps, b0, b = _fit_once(train, inputs, lam)
            pred = _predict(test, inputs, maps, b0, b)
            errors += [(p - y) ** 2 for p, y in zip(pred, test[TARGET].to_list(), strict=True)]
        scores.append((lam, mean(errors)))
    best = min(scores, key=lambda t: (t[1], -t[0]))  # ties: the larger penalty
    return best[0], scores


def quant_v4_signal(
    inputs_df: pl.DataFrame, cfg: Config, variant: str
) -> tuple[pl.DataFrame, V4Fit]:
    """`inputs_df` comes from `v3_inputs`. Signal is null when any input is missing."""
    qcfg: QuantV4Config = cfg.quant_v4
    inputs = INPUTS[variant]
    cal = in_window(inputs_df, cfg).drop_nulls([*inputs, TARGET])
    if cal.height <= len(inputs) + 1:
        raise ValueError(f"{cal.height} complete calibration rows for {len(inputs)} inputs")
    lam, cv = choose_lambda(cal, inputs, qcfg.ridge_lambdas)
    maps, b0, b = _fit_once(cal, inputs, lam)
    offset = mean(_predict(cal, inputs, maps, b0, b))
    complete = inputs_df.drop_nulls(list(inputs))
    preds = dict(zip(complete["accession"].to_list(),
                     (p - offset for p in _predict(complete, inputs, maps, b0, b)), strict=True))
    out = inputs_df.with_columns(
        pl.col("accession").replace_strict(preds, default=None, return_dtype=pl.Float64)
        .alias("signal")
    )
    return out, V4Fit(inputs, lam, b0, tuple(b), offset, cal.height, tuple(cv))
