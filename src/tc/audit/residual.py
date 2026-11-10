"""Residualize the Analyst score on the Phase 3 baseline. Fit on calibration_window rows only."""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from tc.events.build import FEATURE_COLUMNS


@dataclass(frozen=True)
class ResidualModel:
    columns: tuple[str, ...]
    dropped: tuple[str, ...]  # all null in the fit sample, so unusable (e.g. no implied move yet)
    coefs: tuple[float, ...]  # intercept first
    n_fit: int


def solve_ols(rows: list[list[float]], y: list[float]) -> list[float]:
    """Normal equations by Gaussian elimination with partial pivoting. Singular raises."""
    k = len(rows[0])
    a = [[sum(r[i] * r[j] for r in rows) for j in range(k)] for i in range(k)]
    b = [sum(r[i] * v for r, v in zip(rows, y, strict=True)) for i in range(k)]
    for col in range(k):
        pivot = max(range(col, k), key=lambda i: abs(a[i][col]))
        if abs(a[pivot][col]) < 1e-12:
            raise ValueError(f"singular design matrix at column {col}")
        a[col], a[pivot] = a[pivot], a[col]
        b[col], b[pivot] = b[pivot], b[col]
        for i in range(col + 1, k):
            f = a[i][col] / a[col][col]
            a[i] = [x - f * p for x, p in zip(a[i], a[col], strict=True)]
            b[i] -= f * b[col]
    out = [0.0] * k
    for i in range(k - 1, -1, -1):
        out[i] = (b[i] - sum(a[i][j] * out[j] for j in range(i + 1, k))) / a[i][i]
    return out


def fit_residual_model(
    calibration: pl.DataFrame,
    score_col: str = "score",
    columns: tuple[str, ...] = FEATURE_COLUMNS,
) -> ResidualModel:
    """Rows with a missing regressor are left out of the fit, not imputed."""
    usable = tuple(c for c in columns if calibration[c].null_count() < calibration.height)
    dropped = tuple(c for c in columns if c not in usable)
    rows = calibration.select(score_col, *usable).drop_nulls()
    if rows.height <= len(usable) + 1:
        raise ValueError(f"{rows.height} complete rows cannot fit {len(usable)} regressors")
    x = [[1.0, *r[1:]] for r in rows.iter_rows()]
    coefs = tuple(solve_ols(x, rows[score_col].to_list()))
    return ResidualModel(usable, dropped, coefs, rows.height)


def fitted_values(model: ResidualModel) -> pl.Expr:
    """The model's fit. Null when any regressor is null."""
    fitted = pl.lit(model.coefs[0])
    for name, coef in zip(model.columns, model.coefs[1:], strict=True):
        fitted = fitted + pl.col(name) * coef
    return fitted


def add_residuals(
    df: pl.DataFrame, model: ResidualModel, score_col: str = "score"
) -> pl.DataFrame:
    """Add `residual` = score minus baseline fit. Null when any regressor or the score is null."""
    return df.with_columns((pl.col(score_col) - fitted_values(model)).alias("residual"))
