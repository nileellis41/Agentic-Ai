"""News-arm portfolio: daily intraday long/short book with risk-based sizing. Pure functions.

Each trading day d, at the 09:00 decision:
  candidates = names with an LLM score, |signal| > threshold, an EWMA vol with enough prior
               returns (through the d-1 close; reset after a calendar break), and a return.
  raw weight = signal / vol; normalised to gross 1, clipped per name; scaled so the ex-ante
               daily vol (names independent) hits the target, never above max_gross;
               multiplied by the brake factor while equity is below the drawdown limit.
  hedge      = SPY at minus the net stock weight, so day P&L = sum w * ret_oc_xs.
  costs      = one round trip on stock gross and on the hedge.
Positions open at the open and close at the close: no overnight risk.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import polars as pl

from tc.news.config import PortfolioSettings

TRADING_DAYS = 252


def ewma_vol(bars: pl.DataFrame, cal: pl.DataFrame, lam: float) -> pl.DataFrame:
    """symbol, date, vol, vol_obs: EWMA daily vol known at d's decision (returns through the
    d-1 close). Restarts after each calendar break, so no return spans the sealed year."""
    seg = cal.select("date", seg=pl.col("break_before").cast(pl.Int64).cum_sum())
    b = (bars.join(seg, on="date", how="inner").sort("symbol", "date")
         .with_columns(r=(pl.col("close") / pl.col("close").shift(1) - 1)
                       .over("symbol", "seg")))
    b = b.with_columns(
        var=(pl.col("r") ** 2).ewm_mean(alpha=1 - lam, adjust=False, ignore_nulls=True)
        .over("symbol", "seg"),
        n=pl.col("r").is_not_null().cast(pl.Int64).cum_sum().over("symbol", "seg"))
    return b.with_columns(
        vol=pl.col("var").sqrt().shift(1).over("symbol", "seg"),
        vol_obs=pl.col("n").shift(1).over("symbol", "seg").fill_null(0),
    ).select("symbol", "date", "vol", "vol_obs")


@dataclass
class DayResult:
    date: object
    names: int
    gross: float
    net: float
    braked: bool
    pnl: float
    cost: float
    equity: float


def day_weights(day: pl.DataFrame, signal: str, p: PortfolioSettings) -> dict[str, float]:
    """Weights before the brake, for one day's candidate rows (signal, vol)."""
    raw = {s: x / v for s, x, v in day.select("symbol", signal, "vol").iter_rows()}
    tot = sum(abs(x) for x in raw.values())
    w = {s: x / tot for s, x in raw.items()}
    vols = dict(day.select("symbol", "vol").iter_rows())
    sigma = math.sqrt(sum((w[s] * vols[s]) ** 2 for s in w))
    k = (p.target_annual_vol / math.sqrt(TRADING_DAYS)) / sigma if sigma > 0 else 1.0
    w = {s: max(-p.max_name_weight, min(p.max_name_weight, x * k)) for s, x in w.items()}
    gross = sum(abs(x) for x in w.values())
    if gross > p.max_gross:
        w = {s: x * p.max_gross / gross for s, x in w.items()}
    return w


def simulate(df: pl.DataFrame, signal: str, threshold: float, p: PortfolioSettings
             ) -> tuple[pl.DataFrame, dict[str, int]]:
    """Run the book over every date in `df` (all panel days in the period, scored or not).
    df needs: date, symbol, <signal>, vol, vol_obs, ret_oc_xs. Returns daily rows and counts
    of why candidates were skipped."""
    skipped = {"below_threshold": 0, "no_vol": 0, "no_return": 0}
    scored = df.filter(pl.col(signal).is_not_null())
    skipped["below_threshold"] = scored.filter(pl.col(signal).abs() <= threshold).height
    c = scored.filter(pl.col(signal).abs() > threshold)
    skipped["no_vol"] = c.filter((pl.col("vol_obs") < p.vol_min_obs)
                                 | pl.col("vol").is_null() | (pl.col("vol") <= 0)).height
    c = c.filter((pl.col("vol_obs") >= p.vol_min_obs) & (pl.col("vol") > 0))
    skipped["no_return"] = c.filter(pl.col("ret_oc_xs").is_null()).height
    c = c.filter(pl.col("ret_oc_xs").is_not_null())
    by_day = {d[0]: g for d, g in c.partition_by("date", as_dict=True).items()}
    equity = peak = p.start_equity_usd
    rows: list[DayResult] = []
    for d in sorted(df["date"].unique().to_list()):
        g = by_day.get(d)
        braked = equity < peak * (1 - p.drawdown_brake)
        if g is None or g.height < p.min_names_per_day:
            rows.append(DayResult(d, 0, 0.0, 0.0, braked, 0.0, 0.0, equity))
            continue
        w = day_weights(g, signal, p)
        if braked:
            w = {s: x * p.brake_factor for s, x in w.items()}
        rets = dict(g.select("symbol", "ret_oc_xs").iter_rows())
        gross, net = sum(abs(x) for x in w.values()), sum(w.values())
        cost = (2 * gross * p.cost_bp_side_stock + 2 * abs(net) * p.cost_bp_side_hedge) / 1e4
        pnl = sum(w[s] * rets[s] for s in w) - cost
        equity *= 1 + pnl
        peak = max(peak, equity)
        rows.append(DayResult(d, len(w), gross, net, braked, pnl, cost, equity))
    return pl.DataFrame([r.__dict__ for r in rows]), skipped


def stats(daily: pl.DataFrame, start_equity: float) -> dict[str, float | int | None]:
    r = daily["pnl"]
    n = daily.height
    eq = daily["equity"]
    peak = eq.cum_max().clip(lower_bound=start_equity)  # a day-1 loss is a drawdown too
    sd = r.std()
    mean = r.mean()
    traded = daily.filter(pl.col("names") > 0)
    t = (mean / sd * math.sqrt(n)) if sd and n > 1 else None
    return {
        "days": n, "days_traded": traded.height,
        "end_equity": float(eq[-1]) if n else start_equity,
        "total_return": float(eq[-1] / start_equity - 1) if n else 0.0,
        "ann_return": float(mean * TRADING_DAYS) if n else None,
        "ann_vol": float(sd * math.sqrt(TRADING_DAYS)) if sd else None,
        "sharpe": float(mean / sd * math.sqrt(TRADING_DAYS)) if sd else None,
        "t_stat": float(t) if t is not None else None,
        "max_drawdown": float((eq / peak - 1).min()) if n else 0.0,
        "hit_rate": float((traded["pnl"] > 0).mean()) if traded.height else None,
        "names_per_day": float(traded["names"].mean()) if traded.height else None,
        "gross": float(traded["gross"].mean()) if traded.height else None,
        "costs_usd_approx": float((daily["cost"] * daily["equity"]).sum()),
        "days_braked": int(daily["braked"].sum()),
    }
