"""Move forecasters (quantile + mean LightGBM) and forecast tests (pinball, Diebold-Mariano)."""

from __future__ import annotations

import math

import numpy as np
import polars as pl

QUANTILES = (0.1, 0.25, 0.5, 0.75, 0.9)


def pinball(y: np.ndarray, q_pred: np.ndarray, q: float) -> float:
    d = y - q_pred
    return float(np.mean(np.maximum(q * d, (q - 1) * d)))


def diebold_mariano(loss_a: np.ndarray, loss_b: np.ndarray) -> tuple[float, float]:
    """DM statistic and two-sided p for mean(loss_a - loss_b) = 0. Events are treated as
    independent (lag-0 variance); negative stat = forecast A has lower loss."""
    d = loss_a - loss_b
    n = len(d)
    if n < 10 or float(np.std(d, ddof=1)) == 0:
        return float("nan"), float("nan")
    stat = float(np.mean(d) / (np.std(d, ddof=1) / math.sqrt(n)))
    p = math.erfc(abs(stat) / math.sqrt(2))
    return stat, p


def matrix(df: pl.DataFrame, features: list[str], sectors: list[str]) -> np.ndarray:
    num = df.select([pl.col(c).cast(pl.Float64) for c in features]).to_numpy()
    sec = np.array([[1.0 if s == n else 0.0 for n in sectors] for s in df["sector"]])
    return np.hstack([num, sec])


def lgbm(objective: str, seed: int, alpha: float | None = None, n_estimators: int = 400):
    import lightgbm as lgb
    kw = dict(objective=objective, n_estimators=n_estimators, learning_rate=0.02,
              num_leaves=15, min_child_samples=40, subsample=0.8, subsample_freq=1,
              colsample_bytree=0.8, reg_lambda=1.0, random_state=seed, deterministic=True,
              force_row_wise=True, verbose=-1)
    if alpha is not None:
        kw["alpha"] = alpha
    return lgb.LGBMRegressor(**kw)


def fit_predict(train: pl.DataFrame, tests: dict[str, pl.DataFrame], features: list[str],
                sectors: list[str], seed: int, valid: pl.DataFrame | None = None
                ) -> dict[str, dict[str, np.ndarray]]:
    """Fits the mean (L2) and quantile models on `train`; returns predictions per test frame.
    With `valid`, the number of trees is set by early stopping on it, then refit on train+valid
    is NOT done (valid stays a held-out year)."""
    import lightgbm as lgb
    x, y = matrix(train, features, sectors), train["abs_move"].to_numpy()
    out: dict[str, dict[str, np.ndarray]] = {k: {} for k in tests}
    specs = [("mean", "regression", None)] + [(f"q{int(q * 100)}", "quantile", q)
                                             for q in QUANTILES]
    for name, obj, alpha in specs:
        m = lgbm(obj, seed, alpha)
        if valid is not None:
            m.fit(x, y, eval_set=[(matrix(valid, features, sectors),
                                   valid["abs_move"].to_numpy())],
                  callbacks=[lgb.early_stopping(50, verbose=False)])
        else:
            m.fit(x, y)
        for k, df in tests.items():
            out[k][name] = m.predict(matrix(df, features, sectors))
    for k in out:  # enforce monotone quantiles (sort across levels per row)
        qs = np.sort(np.vstack([out[k][f"q{int(q * 100)}"] for q in QUANTILES]), axis=0)
        for i, q in enumerate(QUANTILES):
            out[k][f"q{int(q * 100)}"] = qs[i]
    return out
