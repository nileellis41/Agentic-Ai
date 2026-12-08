"""Book metrics of the experiment runner (spec section 4): return, vol, Sharpe, deflated Sharpe,
max drawdown, turnover, trade count, net of costs. Returns are the book's per-period returns in
excess of cash (each book supplies them that way); costs = turnover x bp / 10,000 per period."""

from __future__ import annotations

import math

import numpy as np
from scipy.stats import norm

EULER = 0.5772156649015329


def series_stats(ret: np.ndarray, turnover: np.ndarray, periods: int, bp: float
                 ) -> dict[str, float | int | None]:
    net = np.asarray(ret, float) - np.asarray(turnover, float) * bp / 1e4
    n = len(net)
    if n < 2:
        return {"periods": n}
    sd = float(np.std(net, ddof=1))
    mean = float(np.mean(net))
    wealth = np.cumprod(1 + net)
    peak = np.maximum.accumulate(np.concatenate([[1.0], wealth]))[1:]
    sr = mean / sd if sd > 0 else float("nan")
    z = (net - mean) / sd if sd > 0 else np.zeros(n)
    return {
        "periods": n,
        "ann_return": float(wealth[-1] ** (periods / n) - 1),
        "ann_vol": sd * math.sqrt(periods),
        "sharpe": sr * math.sqrt(periods) if sd > 0 else None,
        "max_drawdown": float(np.min(wealth / peak - 1)),
        "turnover_per_year": float(np.sum(turnover)) / (n / periods),
        "trades": int(np.sum(np.asarray(turnover) > 1e-12)),
        "sr_period": sr,
        "skew": float(np.mean(z ** 3)),
        "kurt": float(np.mean(z ** 4)),
    }


def deflated_sharpe(sr: float, n_obs: int, skew: float, kurt: float,
                    trial_srs: list[float]) -> float | None:
    """Bailey and Lopez de Prado (2014): P(true Sharpe > SR0), SR0 = the expected maximum
    per-period Sharpe of len(trial_srs) trials with the trials' variance (0 for one trial).
    Per-period Sharpe ratios; n_obs = number of periods."""
    if sr is None or math.isnan(sr) or n_obs < 3:
        return None
    n = len(trial_srs)
    sr0 = 0.0
    if n > 1:
        v = float(np.var([s for s in trial_srs if s == s], ddof=1))
        sr0 = math.sqrt(v) * ((1 - EULER) * norm.ppf(1 - 1 / n)
                              + EULER * norm.ppf(1 - 1 / (n * math.e)))
    den = 1 - skew * sr + (kurt - 1) / 4 * sr ** 2
    if den <= 0:
        return None
    return float(norm.cdf((sr - sr0) * math.sqrt(n_obs - 1) / math.sqrt(den)))
