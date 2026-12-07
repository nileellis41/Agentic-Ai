"""Phase 2 baselines. All share one P&L function, one cost model and one split:
fit on train years (2024) only, score the frozen rule on test years (2026).

1. always_short: short every ATM straddle (pure variance risk premium).
2. hist_rule: long if implied < k * hist, short if implied > m * hist; (k, m) grid-searched on 2024.
3. model: P(realized > implied) from logistic / LightGBM; long above `upper`, short below `lower`.
   Thresholds are chosen on leave-one-quarter-out predictions inside 2024, then the model is refit
   on all of 2024 and applied to 2026 unchanged. A secondary expanding walk-forward also refits
   each 2026 quarter on everything before it (thresholds stay frozen).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import polars as pl

from tc.eventvol.config import EventVolConfig
from tc.eventvol.costs import CostModel, StraddleTrade, contracts_for_premium, straddle_pnl
from tc.eventvol.kpis import TradeResult

Signal = Callable[[pl.DataFrame], list[int]]  # +1 long, -1 short, 0 none, one per row


def add_derived(df: pl.DataFrame, hist_col: str) -> pl.DataFrame:
    return df.with_columns(
        implied_hist_ratio=pl.col("implied_move") / pl.col(hist_col),
        log_market_cap=pl.col("market_cap").log(),
        is_bmo=(pl.col("timing") == "bmo").cast(pl.Float64),
        quarter=pl.col("entry_date").dt.quarter(),
    )


def tradable(df: pl.DataFrame, exit_: str) -> pl.DataFrame:
    """Usable events with both exit legs priced at this exit (same sample for every strategy)."""
    return df.filter(pl.col("exclude_reason").is_null()
                     & pl.col(f"call_exit_{exit_}").is_not_null()
                     & pl.col(f"put_exit_{exit_}").is_not_null())


def trade_results(df: pl.DataFrame, sides: list[int], exit_: str, cm: CostModel,
                  premium: float) -> list[TradeResult]:
    out = []
    for row, side in zip(df.iter_rows(named=True), sides, strict=True):
        if side == 0:
            continue
        n = contracts_for_premium(premium, row["call_entry"], row["put_entry"])
        t = StraddleTrade(side, n, row["call_entry"], row["put_entry"],
                          row[f"call_exit_{exit_}"], row[f"put_exit_{exit_}"])
        pnl, ret = straddle_pnl(t, cm)
        out.append(TradeResult(row["entry_ts"], row["symbol"], side, ret, pnl))
    return out


def total_ret(df: pl.DataFrame, sides: list[int], exit_: str, cm: CostModel,
              premium: float) -> tuple[float, int]:
    tr = trade_results(df, sides, exit_, cm, premium)
    return sum(t.ret for t in tr), len(tr)


# --- baseline 1 ---------------------------------------------------------------------------

def always(side: int) -> Signal:
    return lambda df: [side] * df.height


# --- baseline 2 ---------------------------------------------------------------------------

def hist_rule(k: float, m: float, hist_col: str) -> Signal:
    def sig(df: pl.DataFrame) -> list[int]:
        out = []
        for im, h in zip(df["implied_move"], df[hist_col], strict=True):
            if h is None or im is None or h <= 0:
                out.append(0)
            elif im < k * h:
                out.append(1)
            elif im > m * h:
                out.append(-1)
            else:
                out.append(0)
        return out
    return sig


@dataclass(frozen=True)
class Fit:
    params: dict
    train_total_ret: float
    train_trades: int


def fit_hist_rule(train: pl.DataFrame, ev: EventVolConfig, exit_: str, cm: CostModel) -> Fit:
    hr, tr = ev.baselines.hist_rule, ev.trading
    best: Fit | None = None
    for k in hr.k_grid:
        for m in hr.m_grid:
            if k >= m:
                continue
            tot, n = total_ret(train, hist_rule(k, m, hr.hist_column)(train), exit_, cm,
                               tr.premium_per_trade)
            if n >= tr.fit_min_trades and (best is None or tot > best.train_total_ret):
                best = Fit({"k": k, "m": m}, tot, n)
    if best is None:
        raise ValueError("no hist-rule pair reached fit_min_trades")
    return best


# --- baseline 3 ---------------------------------------------------------------------------

def _matrix(df: pl.DataFrame, cols: list[str], sectors: list[str]) -> np.ndarray:
    num = df.select([pl.col(c).cast(pl.Float64) for c in cols]).to_numpy()
    sec = np.array([[1.0 if s == name else 0.0 for name in sectors] for s in df["sector"]])
    return np.hstack([num, sec]) if len(sectors) else num


class ProbModel:
    """Fit/predict wrapper. `kind` in {logistic, lgbm}. Logistic drops rows with any missing
    feature (counted in `dropped`); LightGBM routes missing values natively."""

    def __init__(self, kind: str, ev: EventVolConfig) -> None:
        self.kind, self.ev = kind, ev
        mb = ev.baselines.model
        self.cols = mb.logistic_features if kind == "logistic" else mb.numeric_features
        self.sectors = sorted(ev.sectors)
        self.dropped = 0

    def _complete(self, df: pl.DataFrame) -> pl.Series:
        return pl.all_horizontal([pl.col(c).is_not_null() & pl.col(c).is_not_nan()
                                  for c in self.cols])

    def fit(self, df: pl.DataFrame) -> ProbModel:
        mb = self.ev.baselines.model
        if self.kind == "logistic":
            from sklearn.linear_model import LogisticRegression
            from sklearn.pipeline import make_pipeline
            from sklearn.preprocessing import StandardScaler
            d = df.filter(self._complete(df))
            self.dropped += df.height - d.height
            x, y = _matrix(d, self.cols, self.sectors), d[mb.target].cast(pl.Int8).to_numpy()
            self.m = make_pipeline(StandardScaler(), LogisticRegression(C=mb.logistic_c,
                                                                        max_iter=2000))
            self.m.fit(x, y)
        else:
            import lightgbm as lgb
            p = mb.lgbm
            self.m = lgb.LGBMClassifier(
                n_estimators=p.n_estimators, learning_rate=p.learning_rate,
                num_leaves=p.num_leaves, min_child_samples=p.min_child_samples,
                subsample=p.subsample, subsample_freq=p.subsample_freq,
                colsample_bytree=p.colsample_bytree, random_state=p.seed, deterministic=True,
                force_row_wise=True, verbose=-1)
            self.m.fit(_matrix(df, self.cols, self.sectors),
                       df[mb.target].cast(pl.Int8).to_numpy())
        return self

    def predict(self, df: pl.DataFrame) -> list[float | None]:
        """None where logistic features are missing (no trade, counted by the caller)."""
        if self.kind == "logistic":
            ok = df.select(self._complete(df)).to_series().to_list()
            out: list[float | None] = [None] * df.height
            idx = [i for i, v in enumerate(ok) if v]
            if idx:
                p = self.m.predict_proba(_matrix(df[idx], self.cols, self.sectors))[:, 1]
                for i, v in zip(idx, p, strict=True):
                    out[i] = float(v)
            return out
        return [float(v) for v in self.m.predict_proba(
            _matrix(df, self.cols, self.sectors))[:, 1]]


def prob_signal(probs: list[float | None], upper: float, lower: float) -> list[int]:
    return [0 if p is None or math.isnan(p) else (1 if p > upper else (-1 if p < lower else 0))
            for p in probs]


def oof_probs(train: pl.DataFrame, kind: str, ev: EventVolConfig) -> list[float | None]:
    """Leave-one-quarter-out predictions inside the training year(s)."""
    out: list[float | None] = [None] * train.height
    keys = train.select(pl.concat_str([pl.col("year"), pl.col("quarter")], separator="Q")
                        ).to_series().to_list()
    for q in sorted(set(keys)):
        tr_idx = [i for i, k in enumerate(keys) if k != q]
        te_idx = [i for i, k in enumerate(keys) if k == q]
        m = ProbModel(kind, ev).fit(train[tr_idx])
        for i, p in zip(te_idx, m.predict(train[te_idx]), strict=True):
            out[i] = p
    return out


def fit_thresholds(train: pl.DataFrame, probs: list[float | None], ev: EventVolConfig,
                   exit_: str, cm: CostModel) -> Fit:
    mb, tr = ev.baselines.model, ev.trading
    best: Fit | None = None
    for u in mb.upper_grid:
        for lo in mb.lower_grid:
            if lo >= u:
                continue
            tot, n = total_ret(train, prob_signal(probs, u, lo), exit_, cm, tr.premium_per_trade)
            if n >= tr.fit_min_trades and (best is None or tot > best.train_total_ret):
                best = Fit({"upper": u, "lower": lo}, tot, n)
    if best is None:
        raise ValueError("no threshold pair reached fit_min_trades")
    return best


def walk_forward_probs(train: pl.DataFrame, test: pl.DataFrame, kind: str,
                       ev: EventVolConfig) -> list[float | None]:
    """Expanding: each test quarter is predicted by a model fit on train + earlier test quarters."""
    out: list[float | None] = [None] * test.height
    qs = test["quarter"].to_list()
    for q in sorted(set(qs)):
        prior = test.filter(pl.col("quarter") < q)
        m = ProbModel(kind, ev).fit(pl.concat([train, prior], how="diagonal_relaxed"))
        idx = [i for i, v in enumerate(qs) if v == q]
        for i, p in zip(idx, m.predict(test[idx]), strict=True):
            out[i] = p
    return out
