r"""B1/B2: build the sleeves' panels from the Bloomberg exports that pass the audit.

    uv run python scripts/build_universe.py "C:\Users\naeni\Downloads\Bloomberg Data"

Writes data/parquet/universe/<sleeve>/panel.parquet (git-ignored, never bundled) and each
sleeve's version A daily or monthly series (benchmark.parquet). Prints derived counts only.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import numpy as np
import polars as pl

import decisions
from tc.data import universe as u
from tc.data.rates import dv01_ladder_weights

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ.get("TC_UNIVERSE_DIR") or ROOT / "data" / "parquet" / "universe")
REPORTS = Path(os.environ.get("TC_UNIVERSE_REPORTS") or ROOT / "reports" / "universe")


def write(name: str, panel: pl.DataFrame, bench: pl.DataFrame, sealed: int) -> None:
    u.check(panel, sealed, name)
    (OUT / name).mkdir(parents=True, exist_ok=True)
    panel.write_parquet(OUT / name / "panel.parquet")
    bench.write_parquet(OUT / name / "benchmark.parquet")
    print(f"{name}: {panel.height} rows, {panel['date'].min()}..{panel['date'].max()}, "
          f"{panel.select(pl.col('instrument').n_unique()).item() if 'instrument' in panel.columns else 1} "
          f"instruments; benchmark {bench.height} rows")


def write_hy_daily(folder: Path, sealed: int, ust: pl.DataFrame | None = None) -> None:
    """hy/daily.parquet: daily LF98TRUU, 5Y Treasury and DTB3 for HY's monthly returns."""
    ust = u.ust_total_index(folder, sealed) if ust is None else ust
    d = u.hy_daily(folder, sealed, ust)
    if (d["date"].dt.year() == sealed).any():
        raise ValueError("hy daily: rows in the sealed year")
    (OUT / "hy").mkdir(parents=True, exist_ok=True)
    d.write_parquet(OUT / "hy" / "daily.parquet")
    print(f"hy daily: {d.height} days {d['date'].min()}..{d['date'].max()}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--skip-equity", action="store_true")
    p.add_argument("--hy-daily-only", action="store_true",
                   help="write only hy/daily.parquet (the daily HY inputs) and stop")
    a = p.parse_args()
    sealed = int(decisions.get("evaluation.sealed_year"))
    if a.hy_daily_only:
        write_hy_daily(a.folder, sealed)
        return
    # US rates; version A = equal-DV01 ladder on next month's tenor returns
    rates, daily = u.us_rates(a.folder, sealed)
    tenors = {"ust2": 2.0, "ust5": 5.0, "ust10": 10.0, "ust30": 30.0}
    ys = {k: v.with_columns(pl.col("date").dt.month_end().alias("me")).group_by("me").last()
          for k, v in daily.items()}
    bench = []
    for d, g in rates.group_by("date"):
        yl = {k: float(ys[k].filter(pl.col("me") == d[0])["y"][0]) for k in tenors
              if ys[k].filter(pl.col("me") == d[0]).height}
        if len(yl) < 4:
            continue
        w = dv01_ladder_weights(yl, tenors)
        r = {row["instrument"]: row["ret_next"] for row in g.iter_rows(named=True)}
        bench.append({"date": d[0], "ret": sum(w[k] * r[k] for k in w if k in r)})
    write("us_rates", rates, pl.DataFrame(bench).sort("date"), sealed)
    # FX (no carry-free benchmark set: version A = equal-weight long G10 vs USD, confirm)
    fx = u.fx(a.folder, sealed)
    write("fx", fx, fx.group_by("date").agg(pl.col("ret_next").mean().alias("ret")).sort("date"),
          sealed)
    # commodities (BCOMTR not pulled: version A = equal-weight second-nearby, confirm)
    com, _ = u.commodities(a.folder, sealed)
    write("commodities", com, com.group_by("date").agg(pl.col("ret_next").mean().alias("ret"))
          .sort("date"), sealed)
    # HY weekly (book H); version A: 100% HY and 60/40 HY/Treasury, excess of cash
    ust = u.ust_total_index(a.folder, sealed)
    hy = u.hy(a.folder, sealed, ust)
    bench = hy.select("date", (pl.col("hy_ret_next") - pl.col("cash_next")).alias("ret"),
                      (0.6 * pl.col("hy_ret_next") + 0.4 * pl.col("ust_ret_next")
                       - pl.col("cash_next")).alias("ret_6040"))
    write("hy", hy, bench, sealed)
    assert np.isfinite(hy.select(pl.col("hy_ret_next")).to_numpy()).all()
    write_hy_daily(a.folder, sealed, ust)
    cash = monthly_cash()
    # international bonds (FRED OECD yields, 09_FX hedges); version A = BNDX
    intl = u.intl_bonds(u.FRED_DIR, a.folder, sealed)
    write("intl_bonds", intl, etf_excess("BNDX", cash), sealed)
    # equity: point-in-time S&P 500 (01 -> Alpaca -> FMP); version A = "equal-weight (market cap
    # pending)": equal weight over the same set until CUR_MKT_CAP arrives (Nile 2026-12-08)
    if not a.skip_equity:
        from tc.data.equity_universe import build_panel
        tol = float(decisions.get("sleeves.equity.overlap_tolerance", allow_confirm=True))
        limit = float(decisions.get("sleeves.equity.surprise_filter_limit", allow_confirm=True))
        eq, src, cov = build_panel(a.folder, sealed, tol, limit)
        eq = eq.join(cash, on="date", how="left").with_columns(
            (pl.col("ret_next") - pl.col("cash").fill_null(0.0)).alias("ret_next")).drop("cash")
        bench = eq.group_by("date").agg(pl.col("ret_next").mean().alias("ret")).sort("date")
        write("equity", eq.rename({"ticker": "ticker"}), bench, sealed)
        rep = REPORTS
        rep.mkdir(parents=True, exist_ok=True)
        src.write_csv(rep / "equity_sources.csv")
        cov.write_csv(rep / "equity_coverage.csv")
        print(src.group_by("source").len().sort("source"))
    # combined-book benchmarks: SPY and 60/40 SPY/AGG, monthly, excess of DTB3
    spy, agg = etf_excess("SPY", cash), etf_excess("AGG", cash)
    b = spy.join(agg, on="date", suffix="_agg").select(
        "date", pl.col("ret").alias("spy"), (0.6 * pl.col("ret") + 0.4 * pl.col("ret_agg"))
        .alias("sixty_forty"))
    (OUT / "combined").mkdir(parents=True, exist_ok=True)
    b.write_parquet(OUT / "combined" / "benchmark.parquet")
    print(f"combined benchmarks: {b.height} months")
    print(f"confirm keys read: {sorted(decisions.CONFIRM_READ)}")


def monthly_cash() -> pl.DataFrame:
    """date (month end), cash = DTB3 for the next month (decimal per month)."""
    return (u.us_short().with_columns(pl.col("date").dt.month_end().alias("me"))
            .group_by("me").agg(pl.col("short").last()).sort("me")
            .select(pl.col("me").alias("date"), (pl.col("short") / 100 / 12).alias("cash")))


def etf_excess(sym: str, cash: pl.DataFrame) -> pl.DataFrame:
    """Next month's return of an Alpaca adjusted ETF (etf_bars) in excess of DTB3, by month end."""
    px = (pl.read_parquet(ROOT / "data" / "parquet" / "etf_bars" / f"{sym}.parquet")
          .filter(pl.col("date").dt.year() != 2025).sort("date")
          .with_columns(pl.col("date").dt.month_end().alias("me"))
          .group_by("me").agg(pl.col("close").last()).sort("me"))
    px = px.with_columns((pl.col("close").shift(-1) / pl.col("close") - 1).alias("r"),
                         pl.col("me").shift(-1).alias("nxt"))
    px = px.filter(pl.col("nxt") == pl.col("me").dt.offset_by("1mo").dt.month_end())
    return (px.join(cash, left_on="me", right_on="date", how="left")
            .select(pl.col("me").alias("date"),
                    (pl.col("r") - pl.col("cash").fill_null(0.0)).alias("ret")))


if __name__ == "__main__":
    main()
