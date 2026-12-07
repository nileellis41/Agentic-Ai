"""Per-trade KPIs on event returns (return on entry premium, after costs)."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class TradeResult:
    entry_ts: datetime
    symbol: str
    side: int
    ret: float  # net return on premium
    pnl: float  # net dollars


def max_drawdown(pnls: list[float]) -> float:
    """Largest peak-to-trough fall of cumulative P&L (dollars, <= 0)."""
    peak = cum = 0.0
    worst = 0.0
    for p in pnls:
        cum += p
        peak = max(peak, cum)
        worst = min(worst, cum - peak)
    return worst


def kpis(trades: list[TradeResult], n_events: int) -> dict[str, float | int | None]:
    """`n_events` = events the strategy could have traded (for the participation rate)."""
    t = sorted(trades, key=lambda x: (x.entry_ts, x.symbol))
    r = [x.ret for x in t]
    wins, losses = [x for x in r if x > 0], [x for x in r if x <= 0]
    sd = statistics.stdev(r) if len(r) > 1 else None
    down = [min(x, 0.0) for x in r]
    dd = math.sqrt(sum(x * x for x in down) / len(down)) if r else None
    mean = statistics.fmean(r) if r else None
    return {
        "trades": len(r),
        "share_traded": len(r) / n_events if n_events else None,
        "long": sum(x.side > 0 for x in t),
        "short": sum(x.side < 0 for x in t),
        "mean_ret": mean,
        "hit_rate": len(wins) / len(r) if r else None,
        "avg_win": statistics.fmean(wins) if wins else None,
        "avg_loss": statistics.fmean(losses) if losses else None,
        "sharpe": mean / sd if mean is not None and sd else None,
        "sortino": mean / dd if mean is not None and dd else None,
        "total_pnl": sum(x.pnl for x in t),
        "max_drawdown": max_drawdown([x.pnl for x in t]),
        "worst": min(r) if r else None,
    }


def deflated_sharpe(sr: float, n_obs: int, skew: float, kurt: float, trial_srs: list[float]
                    ) -> float | None:
    """Bailey & Lopez de Prado (2014) DSR: P(true SR > SR0), where SR0 is the expected maximum
    per-trade Sharpe across `trial_srs` under the null. `kurt` is raw (normal = 3)."""
    from statistics import NormalDist
    n_trials = len(trial_srs)
    if n_obs < 3 or n_trials < 2:
        return None
    nd = NormalDist()
    v = statistics.pvariance(trial_srs)
    gamma = 0.5772156649
    sr0 = math.sqrt(v) * ((1 - gamma) * nd.inv_cdf(1 - 1 / n_trials)
                          + gamma * nd.inv_cdf(1 - 1 / (n_trials * math.e)))
    denom = 1 - skew * sr + (kurt - 1) / 4 * sr * sr
    if denom <= 0:
        return None
    return nd.cdf((sr - sr0) * math.sqrt(n_obs - 1) / math.sqrt(denom))


def moments(x: list[float]) -> tuple[float, float]:
    """(skewness, raw kurtosis) of a sample."""
    n = len(x)
    m = statistics.fmean(x)
    sd = statistics.pstdev(x)
    if n < 3 or sd == 0:
        return 0.0, 3.0
    return (sum((v - m) ** 3 for v in x) / n / sd ** 3, sum((v - m) ** 4 for v in x) / n / sd ** 4)
