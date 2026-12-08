"""Equity sleeve data (Nile 2026-12-08, item 7): the point-in-time S&P 500 panel.

Returns per name (sleeves.equity.return_sources): 01_Returns_Regime_v2 total-return index
where valid, else Alpaca daily bars (adjustment=all; data/parquet/universe_bars), else FMP
historical prices (data/parquet/universe_fmp); the source is recorded per name. Where a name's
history switches source, the 20 overlapping days must agree (sleeves.equity.overlap_tolerance).
Monthly rows (month-end t, members at t): mom_12_1, eps_rev_3m (02_Estimates_v2 BEST_EPS 1BF,
3-month change; missing = no revision evidence), surprise (03_Earnings_v2, the latest with an
announcement date before t; |value| > 10 treated as missing), each z-scored across that month's
members; index_weight equal (no market cap pulled); ret_next = next month's return (null when
the name has no price in the next month: it then leaves the investable set). Nothing dated
2025 is read; lookbacks join 2024 to 2026.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from tc.data.bloomberg import read_blocks, sheet_names

ROOT = Path(__file__).resolve().parents[3]


def bbg(t: str) -> str:
    return t.replace(" US Equity", "").strip()


def returns_01(folder: Path, sealed: int) -> dict[str, pl.DataFrame]:
    out = {}
    f = folder / "01_Returns_Regime_v2.xlsx"
    for sh in sheet_names(f):
        if sh.startswith("R") and sh[1:].isdigit():
            for b in read_blocks(f, sh, sealed):
                df = b.frame()
                if df.height and "TR Index" in df.columns:
                    out[bbg(b.ticker)] = df.select("date", pl.col("TR Index").alias("px")) \
                        .drop_nulls().sort("date")
    return out


def bars(dataset: str, ticker: str) -> pl.DataFrame | None:
    f = ROOT / "data" / "parquet" / dataset / f"{ticker.replace('/', '.')}.parquet"
    if not f.is_file():
        return None
    d = pl.read_parquet(f).select("date", pl.col("close").alias("px")).drop_nulls().sort("date")
    return d if d.height else None


def daily_returns(px: pl.DataFrame) -> pl.DataFrame:
    return px.sort("date").with_columns((pl.col("px") / pl.col("px").shift(1) - 1).alias("r"))\
        .drop_nulls("r").select("date", "r")


def overlap_ok(a: pl.DataFrame, b: pl.DataFrame, tol: float, days: int = 20
               ) -> tuple[bool | None, float | None]:
    j = daily_returns(a).join(daily_returns(b), on="date", suffix="_b").sort("date").tail(days)
    if j.height < 5:
        return None, None
    d = float((j["r"] - j["r_b"]).abs().mean())
    return d <= tol, d


def name_prices(t: str, r01: dict[str, pl.DataFrame], tol: float
                ) -> tuple[pl.DataFrame | None, str, dict]:
    """(daily prices, source, overlap check). 01 first; Alpaca or FMP fill dates 01 lacks."""
    primary = r01.get(t)
    alp = bars("universe_bars", t)
    fmp = bars("universe_fmp", t)
    if primary is None:
        if alp is not None:
            return alp, "alpaca", {}
        if fmp is not None:
            return fmp, "fmp", {}
        return None, "none", {}
    fill = alp if alp is not None else fmp
    if fill is None:
        return primary, "01", {}
    later = fill.filter(pl.col("date") > primary["date"].max())
    earlier = fill.filter(pl.col("date") < primary["date"].min())
    if not later.height and not earlier.height:
        return primary, "01", {}
    ok, diff = overlap_ok(primary, fill, tol)
    # splice in return space: scale the fill to the primary at the switch
    r = pl.concat([daily_returns(earlier.vstack(primary.head(1)) if earlier.height else
                                 primary.head(0)),
                   daily_returns(primary),
                   daily_returns(primary.tail(1).vstack(later)) if later.height else
                   primary.head(0).select("date", pl.lit(0.0).alias("r")).head(0)],
                  how="vertical_relaxed").unique("date").sort("date")
    px = r.with_columns((pl.col("r") + 1).cum_prod().alias("px")).select("date", "px")
    src = "01+" + ("alpaca" if alp is not None else "fmp")
    return px, src, {"overlap_ok": ok, "overlap_mean_abs_diff": diff}


def estimates(folder: Path, sealed: int) -> dict[str, pl.DataFrame]:
    out = {}
    f = folder / "02_Estimates_v2.xlsx"
    for sh in sheet_names(f):
        if sh.startswith("E") and sh[1:].isdigit():
            for b in read_blocks(f, sh, sealed):
                df = b.frame()
                if df.height and "EPS 1BF" in df.columns:
                    e = df.select("date", pl.col("EPS 1BF").alias("eps")).drop_nulls().sort("date")
                    if e.height:
                        out[bbg(b.ticker)] = e
    return out


def surprises(folder: Path, sealed: int, limit: float) -> dict[str, pl.DataFrame]:
    out = {}
    f = folder / "03_Earnings_v2.xlsx"
    for sh in sheet_names(f):
        if sh.startswith("ER"):
            for b in read_blocks(f, sh, sealed):
                df = b.frame()
                if not df.height or "Surprise" not in df.columns:
                    continue
                e = (df.select(pl.col("Announcement Date").alias("ann"),
                               pl.col("Surprise").cast(pl.Float64).alias("surprise"))
                     .drop_nulls().filter(pl.col("surprise").abs() <= limit).sort("ann"))
                if e.height:
                    out[bbg(b.ticker)] = e
    return out


def build_panel(folder: Path, sealed: int, tol: float, limit: float
                ) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """(panel, sources per name, coverage per month)."""
    mem = pl.read_csv(folder / "membership_long.csv", try_parse_dates=True)
    mem = mem.with_columns(pl.col("ticker").map_elements(bbg, return_dtype=pl.Utf8).alias("t"))
    mem = mem.filter(pl.col("date").dt.year() != sealed)
    r01 = returns_01(folder, sealed)
    est = estimates(folder, sealed)
    sur = surprises(folder, sealed, limit)
    month_px, src_rows = {}, []
    for t in sorted(mem["t"].unique().to_list()):
        px, src, chk = name_prices(t, r01, tol)
        src_rows.append({"name": t, "source": src, **chk})
        if px is not None:
            px = px.filter(pl.col("date").dt.year() != sealed)
            month_px[t] = (px.with_columns(pl.col("date").dt.month_end().alias("me"))
                           .group_by("me").agg(pl.col("px").last()).sort("me"))
    rows, cov = [], []
    months = sorted(mem["date"].unique().to_list())
    for me in months:
        members = mem.filter(pl.col("date") == me)["t"].to_list()
        nxt = date(me.year + (me.month == 12), me.month % 12 + 1, 1)
        nxt_me = (pl.Series([nxt]).dt.month_end())[0]
        if nxt.year == sealed:
            continue
        kept, dropped = 0, []
        for t in members:
            mp = month_px.get(t)
            if mp is None:
                dropped.append(t)
                continue
            d = dict(zip(mp["me"].to_list(), mp["px"].to_list(), strict=True))
            if me not in d or nxt_me not in d:
                dropped.append(t)
                continue
            back = [m for m in d if m < me]
            m12 = [m for m in back if (me.year - m.year) * 12 + me.month - m.month == 12]
            m1 = [m for m in back if (me.year - m.year) * 12 + me.month - m.month == 1]
            mom = d[m1[0]] / d[m12[0]] - 1 if m12 and m1 else None
            rev = None
            if t in est:
                e = est[t].filter(pl.col("date") <= me)
                e3 = e.filter(pl.col("date") <= (pl.Series([me]).dt.offset_by("-3mo"))[0])
                if e.height and e3.height and e3["eps"][-1] not in (0, None):
                    rev = e["eps"][-1] / abs(e3["eps"][-1]) - 1
            sp = None
            if t in sur:
                s = sur[t].filter(pl.col("ann") < me)
                sp = s["surprise"][-1] if s.height else None
            rows.append({"date": me, "ticker": t, "mom_12_1": mom, "eps_rev_3m": rev,
                         "surprise": sp, "ret_next": d[nxt_me] / d[me] - 1})
            kept += 1
        cov.append({"date": me, "members": len(members), "investable": kept,
                    "share": kept / len(members), "dropped": ",".join(sorted(dropped))})
    panel = pl.DataFrame(rows, infer_schema_length=None)
    cols = ["mom_12_1", "eps_rev_3m", "surprise"]
    panel = panel.with_columns([((pl.col(c) - pl.col(c).mean().over("date"))
                                 / pl.col(c).std().over("date")).alias(c) for c in cols])
    panel = panel.with_columns((1.0 / pl.len().over("date")).alias("index_weight"))
    for c in cols:  # winsorize extreme cross-sectional z (stated): none; finite only
        panel = panel.with_columns(pl.when(pl.col(c).is_finite()).then(pl.col(c)).otherwise(None)
                                   .alias(c))
    assert np.isfinite(panel["ret_next"].to_numpy()).all()
    return panel, pl.DataFrame(src_rows, infer_schema_length=None), pl.DataFrame(cov)
