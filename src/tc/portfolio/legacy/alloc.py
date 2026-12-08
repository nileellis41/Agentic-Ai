"""Held books F (multi-factor equity) and M (multi-asset risk parity): prereg sections 8-10.

Version A (static) and B (quant) of each book run through one simulator:
- holdings drift with daily returns; the rest of the book sits in cash (3m bill);
- at each close t the target is computed from data up to t only;
- when the one-way distance sum|w - T| / 2 (cash included) exceeds the tolerance, the book
  trades to that target at the NEXT close, paying cost x sum|change in asset weights|;
- every scored period starts holding its target (initial purchase charged).
2025 is sealed: returns dated 2025 and the first return after the gap are dropped, so lookbacks
join 2024 to 2026 and no 2025 value is read. Version C (LLM) plugs in later as a filter on the
target and an extra rebalance trigger; it has its own pre-registration.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

import duckdb
import numpy as np
import polars as pl
import yaml
from pydantic import BaseModel, ConfigDict

from tc.portfolio.engine import _sha, prereg_sections

SEALED_YEAR = 2025
AllocId = Literal["F", "M"]
PeriodName = Literal["calibration", "test", "final"]
FROZEN_CODE = ("src/tc/portfolio/alloc.py",)
M_ASSETS = ("stocks", "t7_10", "tips", "ig", "hy", "gold")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FactorCfg(_Strict):
    mom_lookback: int
    mom_skip: int
    vol_lookback: int
    vol_min_obs: int
    top_n: int


class RiskParityCfg(_Strict):
    vol_lookback: int
    trend_lookback: int
    trend_cut: float
    static_window: tuple[date, date]


class AllocBookCfg(_Strict):
    prereg_sections: list[str]
    periods: dict[PeriodName, tuple[date, date]]
    tolerance: float
    cost_bp: float
    stress_cost_bp: float
    vol_target: float
    cov_lookback: int
    factor: FactorCfg | None = None
    risk_parity: RiskParityCfg | None = None
    benchmark: str


class AllocCfg(_Strict):
    out_dir: Path
    prereg: Path
    macro_dir: Path
    core_bars: Path
    books: dict[AllocId, AllocBookCfg]


def load_alloc_cfg(path: Path) -> AllocCfg:
    cfg = AllocCfg.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    for bid, b in cfg.books.items():
        for name, (a, z) in b.periods.items():
            if a.year <= SEALED_YEAR <= z.year:
                raise ValueError(f"book {bid} period {name} touches the sealed year")
    return cfg


@dataclass(frozen=True)
class AllocCtx:
    root: Path
    cfg: AllocCfg

    def p(self, rel: Path | str) -> Path:
        return (self.root / rel).resolve()

    @property
    def out(self) -> Path:
        return self.p(self.cfg.out_dir)


# --- data -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Panel:
    """Daily returns (T x N) on one calendar, 2025 removed; cash return; benchmark returns."""

    dates: np.ndarray  # datetime64[D]
    names: list[str]
    ret: np.ndarray  # T x N, nan where a name has no return that day
    cash: np.ndarray  # T
    bench: np.ndarray  # T, the context benchmark
    bench_name: str


def drop_sealed(df: pl.DataFrame, value_cols: list[str]) -> pl.DataFrame:
    """Remove 2025 rows, then null the first return after the gap (it spans 2025)."""
    df = df.filter(pl.col("date").dt.year() != SEALED_YEAR).sort("date")
    after_gap = (pl.col("date").dt.year() > SEALED_YEAR) & (
        pl.col("date").shift(1).dt.year() < SEALED_YEAR
    )
    return df.with_columns(
        [pl.when(after_gap).then(None).otherwise(pl.col(c)).alias(c) for c in value_cols]
    )


def _wide_returns_from_prices(long: pl.DataFrame) -> pl.DataFrame:
    """long: symbol, date, close -> wide daily returns (each name on its own dates, then joined)."""
    long = long.filter(pl.col("date").dt.year() != SEALED_YEAR).sort("symbol", "date")
    long = long.with_columns(
        (pl.col("close") / pl.col("close").shift(1).over("symbol") - 1).alias("ret")
    )
    return long.pivot(on="symbol", index="date", values="ret").sort("date")


def macro_cash(ctx: AllocCtx) -> pl.DataFrame:
    b = pl.read_parquet(ctx.p(ctx.cfg.macro_dir) / "returns" / "bucket_returns_daily.parquet")
    return b.filter(pl.col("bucket") == "cash").select(
        pl.col("date").cast(pl.Date), pl.col("ret").alias("cash")
    )


def macro_series(ctx: AllocCtx, ids: list[str]) -> pl.DataFrame:
    """Latest value per (series, date) from the macro cache: long frame symbol, date, close."""
    con = duckdb.connect(str(ctx.p(ctx.cfg.macro_dir) / "cache.duckdb"), read_only=True)
    try:
        q = (
            "select series_id as symbol, date, value as close from obs where series_id in ("
            + ",".join("?" * len(ids))
            + ") and value is not null "
            "qualify row_number() over (partition by series_id, date "
            "order by vintage_date desc nulls last) = 1"
        )
        rows = con.execute(q, ids).fetchall()
        df = pl.DataFrame(
            rows, schema={"symbol": pl.String, "date": pl.Date, "close": pl.Float64}, orient="row"
        )
    finally:
        con.close()
    return df.with_columns(pl.col("date").cast(pl.Date))


def _assemble(
    wide: pl.DataFrame,
    cash: pl.DataFrame,
    bench: pl.DataFrame,
    names: list[str],
    bench_name: str,
    calendar: pl.Series,
) -> Panel:
    cal = pl.DataFrame({"date": calendar}).filter(pl.col("date").dt.year() != SEALED_YEAR)
    df = (
        cal.join(wide, on="date", how="left")
        .join(cash, on="date", how="left")
        .join(bench, on="date", how="left")
        .sort("date")
    )
    df = drop_sealed(df, [*names, "cash", "bench"])
    return Panel(
        dates=df["date"].to_numpy(),
        names=names,
        ret=df.select(names).to_numpy().astype(float),
        cash=df["cash"].fill_null(0.0).to_numpy().astype(float),
        bench=df["bench"].to_numpy().astype(float),
        bench_name=bench_name,
    )


def load_panel_f(ctx: AllocCtx) -> Panel:
    bars = pl.read_parquet(ctx.p(ctx.cfg.core_bars) / "*.parquet").select("symbol", "date", "close")
    wide = _wide_returns_from_prices(bars)
    names = sorted(c for c in wide.columns if c not in ("date", "SPY"))
    bench = wide.select("date", pl.col("SPY").alias("bench"))
    return _assemble(wide.drop("SPY"), macro_cash(ctx), bench, names, "SPY", wide["date"])


def load_panel_m(ctx: AllocCtx) -> Panel:
    px = macro_series(ctx, ["YF_SPY", "YF_GC"])
    wide_px = _wide_returns_from_prices(px).rename({"YF_SPY": "stocks", "YF_GC": "gold_px"})
    b = pl.read_parquet(ctx.p(ctx.cfg.macro_dir) / "returns" / "bucket_returns_daily.parquet")
    hy_src = set(b.filter(pl.col("bucket") == "hy")["source"].unique().to_list())
    if hy_src != {"fund total return YF_VWEHX"}:  # prereg section 9 fixes the VWEHX proxy for M
        raise ValueError(
            f"book M: hy bucket source changed to {hy_src}; M is pre-registered "
            "on the Vanguard VWEHX proxy"
        )
    b = b.filter(pl.col("bucket").is_in(["t7_10", "tips", "ig", "hy"])).select(
        pl.col("date").cast(pl.Date), "bucket", "ret"
    )
    buckets = b.pivot(on="bucket", index="date", values="ret")
    cash = macro_cash(ctx)
    cal = wide_px.filter(pl.col("stocks").is_not_null())["date"]  # US stock trading days
    wide = (
        pl.DataFrame({"date": cal})
        .join(wide_px, on="date", how="left")
        .join(buckets, on="date", how="left")
        .join(cash, on="date", how="left")
        .with_columns((pl.col("gold_px") + pl.col("cash").fill_null(0.0)).alias("gold"))
        .drop("gold_px", "cash")
    )
    bench = wide.select("date", (0.6 * pl.col("stocks") + 0.4 * pl.col("t7_10")).alias("bench"))
    return _assemble(wide, cash, bench, list(M_ASSETS), "60/40", cal)


# --- targets (each uses rows <= t only) -------------------------------------------------------


Target = Callable[[int], np.ndarray]


def _vol_scale(p: Panel, t: int, w: np.ndarray, lookback: int, target: float) -> np.ndarray:
    """Scale long-only weights so the ex-ante vol (last `lookback` days) is at most `target`."""
    if w.sum() <= 0:
        return w
    window = np.nan_to_num(p.ret[max(0, t - lookback + 1) : t + 1], nan=0.0)
    if len(window) < 20:
        return w
    vol = float(np.std(window @ w, ddof=1)) * math.sqrt(252)
    return w * min(1.0, target / vol) if vol > 0 else w


def alive(p: Panel, t: int, days: int = 10) -> np.ndarray:
    """Names with a return in the last `days` rows (the day after the 2025 gap is null for all)."""
    return (~np.isnan(p.ret[max(0, t - days + 1) : t + 1])).any(axis=0)


def target_equal(p: Panel) -> Target:
    def f(t: int) -> np.ndarray:
        ok = alive(p, t)
        w = np.zeros(len(p.names))
        if ok.any():
            w[ok] = 1.0 / ok.sum()
        return w

    return f


def target_factor(p: Panel, fc: FactorCfg, vol_target: float, cov_lookback: int) -> Target:
    r = p.ret
    n = r.shape[1]

    def f(t: int) -> np.ndarray:
        w = np.zeros(n)
        if t + 1 < fc.mom_lookback:
            return w
        mom_win = r[t - fc.mom_lookback + 1 : t - fc.mom_skip + 1]
        # a missing day (e.g. the one after the 2025 gap) counts as 0; >10% missing = no score
        enough = (~np.isnan(mom_win)).sum(axis=0) >= 0.9 * len(mom_win)
        mom = np.where(enough, np.prod(1 + np.nan_to_num(mom_win), axis=0) - 1, np.nan)
        vol_win = r[t - fc.vol_lookback + 1 : t + 1]
        cnt = (~np.isnan(vol_win)).sum(axis=0)
        vol = np.where(cnt >= fc.vol_min_obs, np.nanstd(vol_win, axis=0, ddof=1), np.nan)
        ok = ~np.isnan(mom) & ~np.isnan(vol) & (vol > 0) & alive(p, t)
        if ok.sum() < fc.top_n:
            return w

        def z(x: np.ndarray) -> np.ndarray:
            return (x - x[ok].mean()) / x[ok].std(ddof=1)

        score = np.where(ok, z(mom) - z(vol), -np.inf)
        top = np.argsort(-score, kind="stable")[: fc.top_n]
        w[top] = 1.0 / vol[top]
        w /= w.sum()
        return _vol_scale(p, t, w, cov_lookback, vol_target)

    return f


def static_inv_vol(p: Panel, window: tuple[date, date]) -> np.ndarray:
    d = p.dates.astype("datetime64[D]")
    m = (d >= np.datetime64(window[0])) & (d <= np.datetime64(window[1]))
    sd = np.nanstd(p.ret[m], axis=0, ddof=1)
    w = 1.0 / sd
    return w / w.sum()


def target_static(w: np.ndarray) -> Target:
    return lambda t: w.copy()


def target_risk_parity(p: Panel, rc: RiskParityCfg, vol_target: float, cov_lookback: int) -> Target:
    r = np.nan_to_num(p.ret, nan=0.0)
    index = np.cumprod(1 + r, axis=0)  # total-return index on the 2025-free calendar

    def f(t: int) -> np.ndarray:
        n = r.shape[1]
        if t < max(rc.vol_lookback, rc.trend_lookback):
            return np.zeros(n)
        sd = np.std(r[t - rc.vol_lookback + 1 : t + 1], axis=0, ddof=1)
        w = np.where(sd > 0, 1.0 / sd, 0.0)
        w = w / w.sum()
        sma = index[t - rc.trend_lookback + 1 : t + 1].mean(axis=0)
        w = np.where(index[t] < sma, w * rc.trend_cut, w)
        return _vol_scale(p, t, w, cov_lookback, vol_target)

    return f


# --- simulator --------------------------------------------------------------------------------


@dataclass(frozen=True)
class SimResult:
    ret: np.ndarray  # daily book return after costs
    turnover: np.ndarray  # sum |change in asset weights| traded that day
    rebalances: list[int]  # indices of rebalance days
    weights: np.ndarray  # T x N end-of-day asset weights


def simulate(p: Panel, target: Target, start: int, end: int, tol: float, cost: float) -> SimResult:
    """Days start..end inclusive. Holds target(start-1) from the start (initial cost charged on
    day `start`). A breach at close t trades at close t+1 to target(t)."""
    w = target(start - 1)
    rets, turn, reb, ws = [], [], [], []
    pending: np.ndarray | None = None
    first_cost = cost * float(np.abs(w).sum())
    for t in range(start, end + 1):
        rt = np.nan_to_num(p.ret[t], nan=0.0)
        cash_w = 1.0 - w.sum()
        r = float(w @ rt + cash_w * p.cash[t])
        w = w * (1 + rt) / (1 + r)
        traded = 0.0
        if t == start:
            r -= first_cost
            traded = float(np.abs(w).sum())
        if pending is not None:
            traded = float(np.abs(pending - w).sum())
            r -= cost * traded
            w = pending
            pending = None
            reb.append(t)
        tgt = target(t)
        dist = (np.abs(w - tgt).sum() + abs((1 - w.sum()) - (1 - tgt.sum()))) / 2
        if dist > tol:
            pending = tgt
        rets.append(r)
        turn.append(traded)
        ws.append(w.copy())
    return SimResult(np.array(rets), np.array(turn), reb, np.array(ws))


# --- stats, freeze, run -----------------------------------------------------------------------


def stats(ret: np.ndarray, cash: np.ndarray) -> dict[str, float | None]:
    if len(ret) < 20:
        return {
            "ann_return": None,
            "ann_excess": None,
            "ann_vol": None,
            "sharpe": None,
            "max_dd": None,
        }
    g = np.cumprod(1 + ret)
    years = len(ret) / 252
    ex = ret - cash
    sd = float(np.std(ret, ddof=1))
    return {
        "ann_return": float(g[-1] ** (1 / years) - 1),
        "ann_excess": float(np.mean(ex) * 252),
        "ann_vol": sd * math.sqrt(252),
        "sharpe": float(np.mean(ex) / np.std(ex, ddof=1) * math.sqrt(252)) if sd > 0 else None,
        "max_dd": float((g / np.maximum.accumulate(g) - 1).min()),
    }


def freeze_hashes(ctx: AllocCtx, bid: AllocId) -> dict[str, str]:
    bc = ctx.cfg.books[bid]
    text = ctx.p(ctx.cfg.prereg).read_text(encoding="utf-8")
    heads = ("## 0.", *bc.prereg_sections)
    h = {
        f"prereg {' + '.join(heads)}": _sha(prereg_sections(text, heads).encode()),
        f"config books.{bid}": _sha(bc.model_dump_json().encode()),
    }
    for f in FROZEN_CODE:
        h[f] = _sha(ctx.p(f).read_bytes())
    return h


class AllocFrozenError(RuntimeError):
    pass


def freeze(ctx: AllocCtx, bid: AllocId) -> Path:
    path = ctx.out / f"frozen_{bid}.json"
    if path.exists():
        raise AllocFrozenError(f"book {bid} is already frozen; a change needs a new prereg")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "book": bid,
                "frozen_at": datetime.now().isoformat(timespec="seconds"),
                "hashes": freeze_hashes(ctx, bid),
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    return path


def check_frozen(ctx: AllocCtx, bid: AllocId) -> None:
    path = ctx.out / f"frozen_{bid}.json"
    if not path.exists():
        raise AllocFrozenError(f"book {bid} is not frozen: run `freeze` first")
    want = json.loads(path.read_text(encoding="utf-8"))["hashes"]
    now = freeze_hashes(ctx, bid)
    changed = sorted(k for k in want if want[k] != now.get(k))
    if changed:
        raise AllocFrozenError(f"book {bid}: frozen inputs changed since the freeze: {changed}")


def period_bounds(p: Panel, w: tuple[date, date]) -> tuple[int, int]:
    d = p.dates.astype("datetime64[D]")
    idx = np.where((d >= np.datetime64(w[0])) & (d <= np.datetime64(w[1])))[0]
    if len(idx) == 0:
        raise ValueError(f"no data in {w}")
    start = int(idx[0])
    if start == 0:
        raise ValueError(f"{w}: no history before the period start")
    return start, int(idx[-1])


def build_targets(p: Panel, bid: AllocId, bc: AllocBookCfg) -> dict[str, Target]:
    if bid == "F":
        assert bc.factor is not None
        return {
            "A (static)": target_equal(p),
            "B (quant)": target_factor(p, bc.factor, bc.vol_target, bc.cov_lookback),
        }
    assert bc.risk_parity is not None
    return {
        "A (static)": target_static(static_inv_vol(p, bc.risk_parity.static_window)),
        "B (quant)": target_risk_parity(p, bc.risk_parity, bc.vol_target, bc.cov_lookback),
    }


def run(
    ctx: AllocCtx, bid: AllocId, period: PeriodName, panel: Panel | None = None
) -> dict[str, Any]:
    check_frozen(ctx, bid)
    bc = ctx.cfg.books[bid]
    if period == "final" and not (ctx.out / "runs" / f"{bid}_test.json").exists():
        raise AllocFrozenError(f"book {bid}: run the test period before the final period")
    p = panel or (load_panel_f(ctx) if bid == "F" else load_panel_m(ctx))
    s, e = period_bounds(p, bc.periods[period])
    targets = build_targets(p, bid, bc)
    series, summary_series, sims = [], {}, {}
    cash = p.cash[s : e + 1]
    for name, tf in targets.items():
        base = simulate(p, tf, s, e, bc.tolerance, bc.cost_bp / 1e4)
        stress = simulate(p, tf, s, e, bc.tolerance, bc.stress_cost_bp / 1e4)
        sims[name] = base
        summary_series[name] = {
            **stats(base.ret, cash),
            "stress": stats(stress.ret, cash),
            "rebalances": len(base.rebalances),
            "turnover_per_year": float(base.turnover.sum()) / (len(base.ret) / 252),
            "avg_invested": float(base.weights.sum(axis=1).mean()),
        }
        series.append(pl.DataFrame({"date": p.dates[s : e + 1], "series": name, "ret": base.ret}))
    bench = np.nan_to_num(p.bench[s : e + 1], nan=0.0)
    summary_series[p.bench_name] = stats(bench, cash)
    series.append(pl.DataFrame({"date": p.dates[s : e + 1], "series": p.bench_name, "ret": bench}))
    b = summary_series["B (quant)"]
    passed = bool(
        b["ann_excess"] is not None
        and b["ann_excess"] > 0
        and (b["sharpe"] or 0) > 0
        and (b["stress"]["ann_excess"] or 0) > 0
        and (b["stress"]["sharpe"] or 0) > 0
    )
    w = bc.periods[period]
    summary: dict[str, Any] = {
        "run": f"{bid}_{period}",
        "book": bid,
        "period": period,
        "window": [str(w[0]), str(w[1])],
        "days": e - s + 1,
        "series": summary_series,
        "survivorship_bias": bid == "F",
    }
    if period == "test":
        summary["gate"] = {
            "passed": passed,
            "rule": "B excess return > 0 and Sharpe > 0 at "
            "base and stress costs (prereg sections 8-9)",
        }
        (ctx.out / f"gate_{bid}.json").write_text(
            json.dumps({"passed": passed, "run": f"{bid}_test"})
        )
    for sub in ("books", "runs", "trades"):
        (ctx.out / sub).mkdir(parents=True, exist_ok=True)
    pl.concat(series).with_columns(pl.col("date").cast(pl.Date)).write_parquet(
        ctx.out / "books" / f"{bid}_{period}.parquet"
    )
    bw = sims["B (quant)"].weights
    names = list(p.names)
    pl.DataFrame(
        {"date": p.dates[s : e + 1], **{n: bw[:, i] for i, n in enumerate(names)}}
    ).with_columns(pl.col("date").cast(pl.Date)).write_parquet(
        ctx.out / "trades" / f"{bid}_{period}_weights.parquet"
    )
    (ctx.out / "runs" / f"{bid}_{period}.json").write_text(
        json.dumps(summary, indent=1, default=str), encoding="utf-8"
    )
    return summary
