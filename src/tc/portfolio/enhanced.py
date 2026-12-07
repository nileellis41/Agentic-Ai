"""Stock-picking v2, enhanced index ("F2"): docs/portfolio_prereg.md section 11.

Month-end signals from filed data and prices (point-in-time), sector-neutral composite z, then
- V1: cap weight x (1 + 0.5 z), clipped to [0, 3x cap], sector totals = cap-weighted 95;
- V2: 40 names chosen within sectors with a rank buffer, equal weight inside each sector;
- V3: V1 plus SUE;
- baselines A (equal 95), A2 (cap-weighted 95) and SPY.
Daily simulation: holdings drift; the target moves with prices between month-ends; trades at the
next close when drift passes the band. 2025 is sealed: no price, return or filing from 2025 is
read (filings filed in 2025 or for periods ending in 2025 are dropped).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

import numpy as np
import polars as pl
import yaml
from pydantic import BaseModel, ConfigDict

from tc.config import FinancialsConfig, load_config
from tc.features.financials import last_quarters, quarter_series
from tc.portfolio.alloc import drop_sealed, macro_cash
from tc.portfolio.engine import _sha, prereg_sections

SEALED_YEAR = 2025
PeriodName = Literal["calibration", "test", "final"]
VARIANTS = ("V1", "V2", "V3")
FROZEN_CODE = ("src/tc/portfolio/enhanced.py",)
FORMS = ("10-Q", "10-K", "10-Q/A", "10-K/A", "10-KT")
GP_TAGS = ("GrossProfit",)
REV_TAGS = ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet")
COST_TAGS = ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold")
NI_TAGS = ("NetIncomeLoss", "ProfitLoss")
EPS_TAGS = ("EarningsPerShareDiluted", "EarningsPerShareBasic")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SignalCfg(_Strict):
    mom_lookback: int
    mom_skip: int
    min_sector_names: int
    sue_quarters: int
    sue_min_quarters: int


class TiltCfg(_Strict):
    strength: float
    max_multiple: float


class ConcCfg(_Strict):
    total_names: int
    exit_multiple: float


class EnhancedCfg(_Strict):
    out_dir: Path
    prereg: Path
    prereg_sections: list[str]
    macro_dir: Path
    bars_adjusted: Path
    bars_split_only: Path
    bars_raw: Path
    facts: Path
    sectors: Path
    ff_dir: Path
    periods: dict[PeriodName, tuple[date, date]]
    signals: SignalCfg
    tilt: TiltCfg
    concentrated: ConcCfg
    tolerance_active: float
    tolerance_baseline: float
    cost_bp: float
    stress_cost_bp: float
    pass_variant: Literal["V1", "V2", "V3"]


def load_enhanced_cfg(path: Path) -> EnhancedCfg:
    cfg = EnhancedCfg.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    for name, (a, z) in cfg.periods.items():
        if a.year <= SEALED_YEAR <= z.year:
            raise ValueError(f"period {name} touches the sealed year")
    return cfg


@dataclass(frozen=True)
class Ctx:
    root: Path
    cfg: EnhancedCfg

    def p(self, rel: Path | str) -> Path:
        return (self.root / rel).resolve()

    @property
    def out(self) -> Path:
        return self.p(self.cfg.out_dir)


# --- data -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Data:
    dates: np.ndarray  # trading days, 2025 removed
    names: list[str]
    ret: np.ndarray  # T x N adjusted daily returns (nan = no return)
    split_px: np.ndarray  # T x N split-only adjusted close (nan before listing)
    spy: np.ndarray  # T SPY total return
    cash: np.ndarray  # T 3m bill
    sector: list[str]


def _wide(df: pl.DataFrame, value: str, cal: pl.DataFrame) -> pl.DataFrame:
    w = df.pivot(on="symbol", index="date", values=value)
    return cal.join(w, on="date", how="left").sort("date")


def load_data(ctx: Ctx) -> Data:
    c = ctx.cfg
    adj = pl.read_parquet(ctx.p(c.bars_adjusted) / "*.parquet").select("symbol", "date", "close")
    adj = (
        adj.filter(pl.col("date").dt.year() != SEALED_YEAR)
        .sort("symbol", "date")
        .with_columns((pl.col("close") / pl.col("close").shift(1).over("symbol") - 1).alias("ret"))
    )
    sec = pl.read_parquet(ctx.p(c.sectors)).select("symbol", "sector").unique("symbol")
    names = sorted(sec["symbol"].to_list())
    cal = adj.filter(pl.col("symbol") == "SPY").select("date").sort("date")
    ret_w = drop_sealed(_wide(adj, "ret", cal), [*names, "SPY"])
    split = pl.read_parquet(ctx.p(c.bars_split_only) / "*.parquet").select(
        "symbol", "date", "close"
    )
    split = split.filter(pl.col("symbol").is_in(names) & (pl.col("date").dt.year() != SEALED_YEAR))
    split_w = _wide(split, "close", cal)
    cash = cal.join(macro_cash_ctx(ctx), on="date", how="left")
    smap = dict(sec.iter_rows())
    return Data(
        dates=cal["date"].to_numpy(),
        names=names,
        ret=ret_w.select(names).to_numpy().astype(float),
        split_px=split_w.select(names).to_numpy().astype(float),
        spy=ret_w["SPY"].to_numpy().astype(float),
        cash=cash["cash"].fill_null(0.0).to_numpy().astype(float),
        sector=[smap[n] for n in names],
    )


def macro_cash_ctx(ctx: Ctx) -> pl.DataFrame:
    @dataclass(frozen=True)
    class _C:  # macro_cash reads ctx.p(ctx.cfg.macro_dir)
        cfg: Any
        root: Path

        def p(self, rel: Path | str) -> Path:
            return (self.root / rel).resolve()

    return macro_cash(_C(cfg=ctx.cfg, root=ctx.root))  # type: ignore[arg-type]


def load_facts(ctx: Ctx) -> pl.DataFrame:
    """All filed facts, minus anything filed in 2025 or for a period ending in 2025 (seal)."""
    f = pl.read_parquet(ctx.p(ctx.cfg.facts) / "*.parquet")
    return f.filter(
        pl.col("form").is_in(FORMS)
        & (pl.col("filed").dt.year() != SEALED_YEAR)
        & (pl.col("end").dt.year() != SEALED_YEAR)
    )


def raw_close_at(ctx: Ctx) -> pl.DataFrame:
    raw = pl.read_parquet(ctx.p(ctx.cfg.bars_raw) / "*.parquet").select("symbol", "date", "close")
    return raw.filter(pl.col("date").dt.year() != SEALED_YEAR).sort("symbol", "date")


# --- point-in-time fundamentals -----------------------------------------------------------------


def known(facts: pl.DataFrame, cutoff: date, unit: str) -> pl.DataFrame:
    """Facts filed before `cutoff` (usable from the day after filing), latest per period."""
    return (
        facts.filter((pl.col("filed") < cutoff) & (pl.col("unit") == unit))
        .sort("filed", "accn")
        .unique(subset=["tag", "start", "end"], keep="last", maintain_order=True)
    )


def _first_quarters(
    k: pl.DataFrame, tags: tuple[str, ...], fc: FinancialsConfig
) -> dict[date, float]:
    """Quarter values, first tag in priority order per quarter end."""
    out: dict[date, float] = {}
    for t in tags:
        for e, v in quarter_series(k, t, fc).items():
            out.setdefault(e, v)
    return out


def ttm(series: dict[date, float], fc: FinancialsConfig) -> tuple[float, date] | None:
    """Sum of the latest 4 contiguous quarters. Steps back past a gap (e.g. the sealed 2025
    quarters) to the most recent run of 4 that exists, so 2026 uses the latest earlier figures."""
    for end in sorted(series, reverse=True):
        q = last_quarters(series, end, 4, fc)
        if q:
            return sum(series[d] for d in q), end
    return None


def fundamentals(facts_sym: pl.DataFrame, cutoff: date, fc: FinancialsConfig) -> dict[str, Any]:
    k = known(facts_sym, cutoff, "USD")
    gp = _first_quarters(k, GP_TAGS, fc)
    if not gp:
        rev, cost = _first_quarters(k, REV_TAGS, fc), _first_quarters(k, COST_TAGS, fc)
        gp = {e: rev[e] - cost[e] for e in rev if e in cost}
    gp_ttm, ni_ttm = ttm(gp, fc), ttm(_first_quarters(k, NI_TAGS, fc), fc)
    assets = k.filter((pl.col("tag") == "Assets") & pl.col("start").is_null()).sort("end")
    a = float(assets["val"][-1]) if assets.height else None
    sh = known(facts_sym, cutoff, "shares")
    cover = (
        sh.filter(pl.col("tag") == "EntityCommonStockSharesOutstanding")
        .unique(subset=["accn", "end", "val"])
        .group_by("accn", "end", "filed")
        .agg(pl.col("val").sum())
        .sort("filed", "end")
    )
    if cover.height:
        shares, shares_date = float(cover["val"][-1]), cover["end"][-1]
    else:
        wa = sh.filter(
            (pl.col("tag") == "WeightedAverageNumberOfDilutedSharesOutstanding")
            & pl.col("start").is_not_null()
        ).sort("end", "filed")
        shares, shares_date = (float(wa["val"][-1]), wa["end"][-1]) if wa.height else (None, None)
    eps_k = known(facts_sym, cutoff, "USD/shares")
    eps = _first_quarters(eps_k, EPS_TAGS, fc)
    return {
        "gp_ttm": gp_ttm[0] if gp_ttm else None,
        "ni_ttm": ni_ttm[0] if ni_ttm else None,
        "assets": a,
        "shares": shares,
        "shares_date": shares_date,
        "eps_q": eps,
    }


def sue(eps_q: dict[date, float], n: int, min_n: int, tolerance: int = 10) -> float | None:
    """(latest quarter EPS - same quarter a year earlier) / std of that change over n quarters."""
    ends = sorted(eps_q)
    diffs: list[tuple[date, float]] = []
    for e in ends:
        prior = [d for d in ends if abs((e - d).days - 364) <= tolerance + 7]
        if prior:
            diffs.append((e, eps_q[e] - eps_q[prior[-1]]))
    if len(diffs) < min_n + 1:
        return None
    last = [d for _, d in diffs[-(n + 1) :]]
    hist = last[:-1]
    if len(hist) < min_n:
        return None
    sd = float(np.std(hist, ddof=1))
    return last[-1] / sd if sd > 0 else None


# --- signals ----------------------------------------------------------------------------------


def month_ends(dates: np.ndarray) -> list[int]:
    d = dates.astype("datetime64[M]")
    return [i for i in range(len(d) - 1) if d[i] != d[i + 1]] + [len(d) - 1]


def momentum(ret: np.ndarray, t: int, lookback: int, skip: int) -> np.ndarray:
    if t + 1 < lookback:
        return np.full(ret.shape[1], np.nan)
    w = ret[t - lookback + 1 : t - skip + 1]
    enough = (~np.isnan(w)).sum(axis=0) >= 0.9 * len(w)
    return np.where(enough, np.prod(1 + np.nan_to_num(w), axis=0) - 1, np.nan)


def sector_z(x: np.ndarray, sector: list[str], min_n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    secs = np.array(sector)
    for s in set(sector):
        m = (secs == s) & ~np.isnan(x)
        if m.sum() >= min_n:
            sd = x[m].std(ddof=1)
            if sd > 0:
                out[m] = (x[m] - x[m].mean()) / sd
    return out


@dataclass(frozen=True)
class Signals:
    t: int  # month-end index
    z: dict[str, np.ndarray]  # composite per variant set: "base" (3 signals), "sue" (4)
    shares: np.ndarray
    share_px: np.ndarray  # raw close at the share-count date
    share_split_px: np.ndarray  # split-only close at the share-count date
    missing: dict[str, int]


def build_signals(ctx: Ctx, data: Data) -> list[Signals]:
    fc = load_config(ctx.root / "config" / "config.yaml").financials
    facts = load_facts(ctx)
    by_sym = {s: facts.filter(pl.col("symbol") == s) for s in data.names}
    raw = raw_close_at(ctx)
    raw_by = {s: raw.filter(pl.col("symbol") == s) for s in data.names}
    d64 = data.dates.astype("datetime64[D]")
    sc = ctx.cfg.signals
    out = []
    for t in month_ends(data.dates):
        cutoff: date = d64[t].astype(object)  # facts filed before today: usable today
        mom = momentum(data.ret, t, sc.mom_lookback, sc.mom_skip)
        n = len(data.names)
        gpa, ey, su = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
        shares, spx, sspx = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
        for i, s in enumerate(data.names):
            f = fundamentals(by_sym[s], cutoff, fc)
            if f["shares"] and f["shares_date"] is not None:
                r = raw_by[s].filter(pl.col("date") <= f["shares_date"]).tail(1)
                j = np.searchsorted(d64, np.datetime64(f["shares_date"]), side="right") - 1
                if r.height and j >= 0 and not np.isnan(data.split_px[j, i]):
                    shares[i], spx[i], sspx[i] = (
                        f["shares"],
                        float(r["close"][0]),
                        data.split_px[j, i],
                    )
            cap = (
                shares[i] * spx[i] * data.split_px[t, i] / sspx[i]
                if not np.isnan(shares[i]) and not np.isnan(data.split_px[t, i])
                else np.nan
            )
            if f["gp_ttm"] is not None and f["assets"]:
                gpa[i] = f["gp_ttm"] / f["assets"]
            if f["ni_ttm"] is not None and cap and not np.isnan(cap) and cap > 0:
                ey[i] = f["ni_ttm"] / cap
            v = sue(f["eps_q"], sc.sue_quarters, sc.sue_min_quarters)
            su[i] = np.nan if v is None else v
        zs = {
            k: sector_z(v, data.sector, sc.min_sector_names)
            for k, v in (("mom", mom), ("gpa", gpa), ("ey", ey), ("sue", su))
        }
        base = (
            np.nanmean(np.vstack([zs["mom"], zs["gpa"], zs["ey"]]), axis=0) if n else np.array([])
        )
        with_sue = np.nanmean(np.vstack([zs["mom"], zs["gpa"], zs["ey"], zs["sue"]]), axis=0)
        out.append(
            Signals(
                t=t,
                z={"base": np.nan_to_num(base), "sue": np.nan_to_num(with_sue)},
                shares=shares,
                share_px=spx,
                share_split_px=sspx,
                missing={k: int(np.isnan(v).sum()) for k, v in zs.items()},
            )
        )
    return out


# --- targets ----------------------------------------------------------------------------------


def caps(data: Data, sig: Signals, t: int) -> np.ndarray:
    """Market cap at day t: shares x raw close at the count date, rolled by split-only prices."""
    c = sig.shares * sig.share_px * data.split_px[t] / sig.share_split_px
    alive = (~np.isnan(data.ret[max(0, t - 9) : t + 1])).any(axis=0)
    return np.where(np.isfinite(c) & (c > 0) & alive, c, 0.0)


def sector_totals(cap: np.ndarray, sector: list[str]) -> dict[str, float]:
    tot = cap.sum()
    secs = np.array(sector)
    return {s: float(cap[secs == s].sum() / tot) if tot > 0 else 0.0 for s in set(sector)}


def rescale_sectors(w: np.ndarray, cap: np.ndarray, sector: list[str]) -> np.ndarray:
    secs = np.array(sector)
    tgt = sector_totals(cap, sector)
    out = np.zeros_like(w)
    for s, share in tgt.items():
        m = secs == s
        if w[m].sum() > 0:
            out[m] = w[m] / w[m].sum() * share
    return out / out.sum() if out.sum() > 0 else out


def tilt_weights(cap: np.ndarray, z: np.ndarray, sector: list[str], tc: TiltCfg) -> np.ndarray:
    capw = cap / cap.sum() if cap.sum() > 0 else cap
    w = np.clip(capw * (1 + tc.strength * z), 0.0, tc.max_multiple * capw)
    return rescale_sectors(w, cap, sector)


def concentrated_pick(
    z: np.ndarray, cap: np.ndarray, sector: list[str], held: set[int], cc: ConcCfg
) -> set[int]:
    secs = np.array(sector)
    n_total = len([s for s in sector])
    picked: set[int] = set()
    for s in sorted(set(sector)):
        idx = [i for i in np.where(secs == s)[0] if cap[i] > 0]
        k = max(1, round(cc.total_names * (secs == s).sum() / n_total))
        order = sorted(idx, key=lambda i: -z[i])
        rank = {i: r + 1 for r, i in enumerate(order)}
        keep = [i for i in idx if i in held and rank[i] <= math.floor(k * cc.exit_multiple)]
        chosen = sorted(keep, key=lambda i: rank[i])[:k]
        for i in order:
            if len(chosen) >= k:
                break
            if i not in chosen:
                chosen.append(i)
        picked.update(chosen)
    return picked


def concentrated_weights(picked: set[int], cap: np.ndarray, sector: list[str]) -> np.ndarray:
    w = np.zeros(len(cap))
    for i in picked:
        w[i] = 1.0
    return rescale_sectors(w, cap, sector)


# --- simulation -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Sim:
    ret: np.ndarray
    turnover: np.ndarray
    weights: np.ndarray
    rebalances: int


def simulate(data: Data, target_at, start: int, end: int, cost: float, tol_at) -> Sim:  # noqa: ANN001
    """Holds target(start-1) from `start` (initial cost charged). A breach at close t trades at
    close t+1 to the target of day t. tol_at(t, target) gives the one-way band."""
    w = target_at(start - 1)
    rets, turn, ws, reb = [], [], [], 0
    pending = None
    for t in range(start, end + 1):
        rt = np.nan_to_num(data.ret[t], nan=0.0)
        r = float(w @ rt + (1 - w.sum()) * data.cash[t])
        w = w * (1 + rt) / (1 + r)
        traded = float(np.abs(w).sum()) if t == start else 0.0
        if t == start:
            r -= cost * traded
        if pending is not None:
            traded = float(np.abs(pending - w).sum())
            r -= cost * traded
            w, pending = pending, None
            reb += 1
        tgt = target_at(t)
        if np.abs(w - tgt).sum() / 2 > tol_at(t, tgt):
            pending = tgt
        rets.append(r)
        turn.append(traded)
        ws.append(w.copy())
    return Sim(np.array(rets), np.array(turn), np.array(ws), reb)


def make_targets(ctx: Ctx, data: Data, sigs: list[Signals]) -> dict[str, Any]:
    """Target functions per series. Signals of month-end m apply from close m on."""
    tc_, cc = ctx.cfg.tilt, ctx.cfg.concentrated
    ts = np.array([s.t for s in sigs])

    def sig_at(t: int) -> Signals | None:
        j = np.searchsorted(ts, t, side="right") - 1
        return sigs[j] if j >= 0 else None

    def capw(t: int) -> np.ndarray:
        s = sig_at(t)
        c = caps(data, s, t) if s else np.zeros(len(data.names))
        return c / c.sum() if c.sum() > 0 else c

    held_cache: dict[int, set[int]] = {}

    def v2_pick(t_sig: int) -> set[int]:
        if t_sig in held_cache:
            return held_cache[t_sig]
        prev = held_cache.get(max([k for k in held_cache if k < t_sig], default=-1), set())
        s = next(x for x in sigs if x.t == t_sig)
        picked = concentrated_pick(s.z["base"], caps(data, s, t_sig), data.sector, prev, cc)
        held_cache[t_sig] = picked
        return picked

    for s in sigs:  # walk forward once so the buffer sees every month in order
        v2_pick(s.t)

    def v1(t: int, key: str = "base") -> np.ndarray:
        s = sig_at(t)
        if s is None:
            return np.zeros(len(data.names))
        return tilt_weights(caps(data, s, t), s.z[key], data.sector, tc_)

    def v2(t: int) -> np.ndarray:
        s = sig_at(t)
        if s is None:
            return np.zeros(len(data.names))
        return concentrated_weights(v2_pick(s.t), caps(data, s, t), data.sector)

    def eq(t: int) -> np.ndarray:
        alive = (~np.isnan(data.ret[max(0, t - 9) : t + 1])).any(axis=0)
        return alive / alive.sum() if alive.sum() else alive.astype(float)

    return {"V1": v1, "V2": v2, "V3": lambda t: v1(t, "sue"), "A2": capw, "A": eq}


# --- metrics ----------------------------------------------------------------------------------


def perf(r: np.ndarray, cash: np.ndarray) -> dict[str, float | None]:
    if len(r) < 20:
        return {"ann_return": None, "sharpe": None, "max_dd": None, "ann_vol": None}
    g = np.cumprod(1 + r)
    ex = r - cash
    return {
        "ann_return": float(g[-1] ** (252 / len(r)) - 1),
        "sharpe": float(ex.mean() / ex.std(ddof=1) * math.sqrt(252)),
        "ann_vol": float(r.std(ddof=1) * math.sqrt(252)),
        "max_dd": float((g / np.maximum.accumulate(g) - 1).min()),
    }


def relative(r: np.ndarray, b: np.ndarray, cash: np.ndarray) -> dict[str, float]:
    ex, bx = r - cash, b - cash
    beta = float(np.cov(ex, bx, ddof=1)[0, 1] / np.var(bx, ddof=1))
    alpha = float((ex - beta * bx).mean() * 252)
    act = r - b
    te = float(act.std(ddof=1) * math.sqrt(252))
    return {
        "beta": beta,
        "alpha": alpha,
        "tracking_error": te,
        "info_ratio": float(act.mean() * 252 / te) if te > 0 else float("nan"),
        "active_t": float(act.mean() / act.std(ddof=1) * math.sqrt(len(act))),
    }


def factor_regression(ctx: Ctx, dates: np.ndarray, r: np.ndarray) -> dict[str, Any]:
    f = pl.read_parquet(ctx.p(ctx.cfg.ff_dir) / "ff5_mom_daily.parquet").filter(
        pl.col("date").dt.year() != SEALED_YEAR
    )
    df = (
        pl.DataFrame({"date": dates, "r": r})
        .with_columns(pl.col("date").cast(pl.Date))
        .join(f, on="date", how="inner")
    )
    if df.height < 60:
        return {"n": df.height}
    cols = ["mkt_rf", "smb", "hml", "rmw", "cma", "mom"]
    y = (df["r"] - df["rf"]).to_numpy()
    x = np.column_stack([np.ones(df.height), df.select(cols).to_numpy()])
    coef, *_ = np.linalg.lstsq(x, y, rcond=None)
    resid = y - x @ coef
    s2 = resid @ resid / (len(y) - x.shape[1])
    se = np.sqrt(np.diag(s2 * np.linalg.inv(x.T @ x)))
    return {
        "n": df.height,
        "through": str(df["date"].max()),
        "alpha_ann": float(coef[0] * 252),
        "alpha_t": float(coef[0] / se[0]),
        **{
            c: {"beta": float(b), "t": float(b / s)}
            for c, b, s in zip(cols, coef[1:], se[1:], strict=True)
        },
        "r2": float(1 - resid.var() / y.var()),
    }


def deflated(ctx: Ctx, sims: dict[str, Any], cash: np.ndarray) -> dict[str, Any]:
    """Deflated Sharpe of each variant; trials = F v1 quant rules + V1 + V2 + V3 (daily Sharpe)."""
    from tc.eventvol.kpis import deflated_sharpe, moments

    def daily_sr(r: np.ndarray) -> float:
        ex = r - cash
        return float(ex.mean() / ex.std(ddof=1))

    trials = [daily_sr(sims[v][0].ret) for v in VARIANTS]
    f1 = ctx.out / "trades" / "F_test_weights.parquet"
    runs = ctx.out / "runs" / "F_test.json"
    if runs.exists():  # F v1 quant: its annual Sharpe back to daily
        sh = json.loads(runs.read_text(encoding="utf-8"))["series"]["B (quant)"]["sharpe"]
        trials.append(sh / math.sqrt(252))
    out = {"trials": len(trials), "note": "F v1 included" if runs.exists() or f1.exists() else ""}
    for v in VARIANTS:
        r = sims[v][0].ret - cash
        sk, ku = moments(list(r))
        out[v] = deflated_sharpe(daily_sr(sims[v][0].ret), len(r), sk, ku, trials)
    return out


# --- freeze and run ---------------------------------------------------------------------------


def freeze_hashes(ctx: Ctx) -> dict[str, str]:
    c = ctx.cfg
    text = ctx.p(c.prereg).read_text(encoding="utf-8")
    heads = tuple(c.prereg_sections)
    h = {
        f"prereg {' + '.join(heads)}": _sha(prereg_sections(text, heads).encode()),
        "config enhanced": _sha(c.model_dump_json().encode()),
    }
    for f in FROZEN_CODE:
        h[f] = _sha(ctx.p(f).read_bytes())
    return h


class FrozenError(RuntimeError):
    pass


def freeze(ctx: Ctx) -> Path:
    path = ctx.out / "frozen_F2.json"
    if path.exists():
        raise FrozenError("F2 is already frozen; a change needs a new pre-registration")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "book": "F2",
                "frozen_at": datetime.now().isoformat(timespec="seconds"),
                "hashes": freeze_hashes(ctx),
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    return path


def check_frozen(ctx: Ctx) -> None:
    path = ctx.out / "frozen_F2.json"
    if not path.exists():
        raise FrozenError("F2 is not frozen: run `freeze` first")
    want = json.loads(path.read_text(encoding="utf-8"))["hashes"]
    now = freeze_hashes(ctx)
    changed = sorted(k for k in want if want[k] != now.get(k))
    if changed:
        raise FrozenError(f"F2: frozen inputs changed since the freeze: {changed}")


def bounds(data: Data, w: tuple[date, date]) -> tuple[int, int]:
    d = data.dates.astype("datetime64[D]")
    idx = np.where((d >= np.datetime64(w[0])) & (d <= np.datetime64(w[1])))[0]
    return int(idx[0]), int(idx[-1])


def run(
    ctx: Ctx, period: PeriodName, data: Data | None = None, sigs: list[Signals] | None = None
) -> dict[str, Any]:
    check_frozen(ctx)
    c = ctx.cfg
    if period == "final" and not (ctx.out / "runs" / "F2_test.json").exists():
        raise FrozenError("run the test period before the final period")
    data = data or load_data(ctx)
    sigs = sigs if sigs is not None else build_signals(ctx, data)
    s, e = bounds(data, c.periods[period])
    tg = make_targets(ctx, data, sigs)
    cash = data.cash[s : e + 1]
    spy = np.nan_to_num(data.spy[s : e + 1])

    def tol_active(t: int, tgt: np.ndarray) -> float:
        cw = tg["A2"](t)
        return c.tolerance_active * float(np.abs(tgt - cw).sum() / 2)

    def tol_base(t: int, tgt: np.ndarray) -> float:
        return c.tolerance_baseline

    sims: dict[str, tuple[Sim, Sim]] = {}
    for name in ("A", "A2", *VARIANTS):
        tol = tol_base if name in ("A", "A2") else tol_active
        sims[name] = (
            simulate(data, tg[name], s, e, c.cost_bp / 1e4, tol),
            simulate(data, tg[name], s, e, c.stress_cost_bp / 1e4, tol),
        )
    a2 = sims["A2"][0].ret
    out: dict[str, Any] = {}
    for name, (base, stress) in sims.items():
        out[name] = {
            **perf(base.ret, cash),
            "stress": perf(stress.ret, cash),
            "vs_spy": relative(base.ret, spy, cash),
            "vs_a2": relative(base.ret, a2, cash) if name != "A2" else None,
            "turnover_per_year": float(base.turnover[1:].sum() / (len(base.ret) / 252)),
            "rebalances": base.rebalances,
            "avg_names": float((base.weights > 1e-6).sum(axis=1).mean()),
            "factors": factor_regression(ctx, data.dates[s : e + 1], base.ret),
        }
    out["SPY"] = {**perf(spy, cash), "factors": factor_regression(ctx, data.dates[s : e + 1], spy)}
    spy_p = out["SPY"]
    v = out[c.pass_variant]
    beat = {
        k: bool(v[k] is not None and spy_p[k] is not None and v[k] > spy_p[k])
        for k in ("ann_return", "sharpe")
    }
    beat_stress = {
        k: bool(v["stress"][k] is not None and v["stress"][k] > spy_p[k])
        for k in ("ann_return", "sharpe")
    }
    summary: dict[str, Any] = {
        "run": f"F2_{period}",
        "period": period,
        "window": [str(c.periods[period][0]), str(c.periods[period][1])],
        "second_look": period == "test",
        "series": out,
        "beats_spy": {
            "return": beat["ann_return"],
            "sharpe": beat["sharpe"],
            "both": beat["ann_return"] and beat["sharpe"],
            "both_at_stress": beat_stress["ann_return"] and beat_stress["sharpe"],
        },
        "signal_missing_last_month": sigs[-1].missing if sigs else {},
    }
    if period == "test":
        summary["deflated_sharpe"] = deflated(ctx, sims, cash)
        summary["pass"] = summary["beats_spy"]["both"] and summary["beats_spy"]["both_at_stress"]
        (ctx.out / "gate_F2.json").write_text(
            json.dumps({"passed": summary["pass"], "run": "F2_test"})
        )
    for sub in ("books", "runs", "trades"):
        (ctx.out / sub).mkdir(parents=True, exist_ok=True)
    labels = {"A2": "Cap-weighted 95", "A": "Equal weight 95"}
    for vname in VARIANTS:
        frames = [
            pl.DataFrame(
                {
                    "date": data.dates[s : e + 1],
                    "series": f"Enhanced {vname}",
                    "ret": sims[vname][0].ret,
                }
            ),
            pl.DataFrame({"date": data.dates[s : e + 1], "series": labels["A2"], "ret": a2}),
            pl.DataFrame({"date": data.dates[s : e + 1], "series": "SPY", "ret": spy}),
        ]
        pl.concat(frames).with_columns(pl.col("date").cast(pl.Date)).write_parquet(
            ctx.out / "books" / f"F2{vname}_{period}.parquet"
        )
        w = sims[vname][0].weights
        pl.DataFrame(
            {"date": data.dates[s : e + 1], **{n: w[:, i] for i, n in enumerate(data.names)}}
        ).with_columns(pl.col("date").cast(pl.Date)).write_parquet(
            ctx.out / "trades" / f"F2{vname}_{period}_weights.parquet"
        )
    (ctx.out / "runs" / f"F2_{period}.json").write_text(
        json.dumps(summary, indent=1, default=str), encoding="utf-8"
    )
    return summary
