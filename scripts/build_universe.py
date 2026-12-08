r"""B1/B2: build the sleeves' panels from the Bloomberg exports that pass the audit.

    uv run python scripts/build_universe.py "C:\Users\naeni\Downloads\Bloomberg Data"

Writes data/parquet/universe/<sleeve>/panel.parquet (git-ignored, never bundled) and each
sleeve's version A daily or monthly series (benchmark.parquet). Prints derived counts only.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import polars as pl

import decisions
from tc.data import universe as u
from tc.data.rates import dv01_ladder_weights

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "parquet" / "universe"


def write(name: str, panel: pl.DataFrame, bench: pl.DataFrame, sealed: int) -> None:
    u.check(panel, sealed, name)
    (OUT / name).mkdir(parents=True, exist_ok=True)
    panel.write_parquet(OUT / name / "panel.parquet")
    bench.write_parquet(OUT / name / "benchmark.parquet")
    print(f"{name}: {panel.height} rows, {panel['date'].min()}..{panel['date'].max()}, "
          f"{panel.select(pl.col('instrument').n_unique()).item() if 'instrument' in panel.columns else 1} "
          f"instruments; benchmark {bench.height} rows")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    a = p.parse_args()
    sealed = int(decisions.get("evaluation.sealed_year"))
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


if __name__ == "__main__":
    main()
