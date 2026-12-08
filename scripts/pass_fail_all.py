"""Pass/fail for every sleeve and the combined book vs SPY and vs 60/40 SPY/AGG, test and final
windows (Nile 2026-12-08, decision 2). Rule: base_book.must_beat_spy_return_and_sharpe (the
book beats the benchmark on annualized return AND on Sharpe), applied to both benchmarks.

Version B series: the rule-study base items (base rules; the same series run_universe.py
scores). Monthly: HY's weekly weights applied to daily returns by calendar month
(books.hy_monthly, sleeves.combined.hy_month) so every
book is compared with the monthly benchmarks on the same dates. B at evaluation.costs_bp and
evaluation.costs_bp_stress; benchmarks gross. Book and benchmarks are scored on the months
both have (months_without_benchmark lists the book's months left out: the benchmark has no
2024-12 row, whose return would fall in the sealed year).

    uv run python scripts/pass_fail_all.py [--tag substitute]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import polars as pl

import decisions
from tc.agents.sleeves import windows
from tc.experiments.books import DATA, to_monthly
from tc.experiments.evaluate import beats
from tc.experiments.metrics import series_stats

ROOT = Path(__file__).resolve().parents[1]
BOOKS = ("equity", "hy", "us_rates", "intl_bonds", "fx", "commodities")


def stats(df: pl.DataFrame, bp: float) -> dict:
    t = df["turnover"].to_numpy() if "turnover" in df.columns else np.zeros(df.height)
    st = series_stats(df["ret"].to_numpy(), t, 12, bp)
    return {"ann_return": st.get("ann_return"), "sharpe": st.get("sharpe"),
            "months": st["periods"]}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tag", default="substitute")
    a = p.parse_args()
    rule = ROOT / "reports" / "experiments" / "rule_study" / a.tag
    out = ROOT / "reports" / "universe_report" / a.tag
    bench = pl.read_parquet(DATA / "combined" / "benchmark.parquet")
    series = {}
    for b in BOOKS:
        # HY: the weekly weights (sleeve_returns.parquet) applied to daily returns (hy_monthly)
        r = pl.read_parquet(rule / b / "base" / ("sleeve_returns.parquet" if b == "hy"
                                                  else "returns.parquet"))
        series[b] = to_monthly(b, r)
    series["combined"] = pl.read_parquet(out / "combined_returns.parquet").select(
        "date", "ret", "turnover")
    costs = {"base": float(decisions.get("evaluation.costs_bp")),
             "stress": float(decisions.get("evaluation.costs_bp_stress"))}
    rows = []
    for name, s in series.items():
        for wname in ("test", "final"):
            lo, hi = windows("other")[wname]
            w = s.filter((pl.col("date") >= lo) & (pl.col("date") <= hi))
            dropped = w.join(bench, on="date", how="anti")["date"].to_list()
            w = w.join(bench.select("date"), on="date", how="semi")  # months both have
            bw = bench.join(w.select("date"), on="date", how="semi")
            for cost, bp in costs.items():
                bs = stats(w, bp)
                row = {"book": name, "window": wname, "cost": cost, "months": bs["months"],
                       "months_without_benchmark": ", ".join(str(d) for d in dropped),
                       "B_ann_return": bs["ann_return"], "B_sharpe": bs["sharpe"]}
                for col, lab in (("spy", "spy"), ("sixty_forty", "6040")):
                    ref = stats(bw.select("date", pl.col(col).alias("ret")), 0.0)
                    row[f"{lab}_ann_return"] = ref["ann_return"]
                    row[f"{lab}_sharpe"] = ref["sharpe"]
                    row[f"beats_{lab}"] = beats(bs, ref)
                rows.append(row)
    df = pl.DataFrame(rows, infer_schema_length=None)
    df.write_csv(out / "pass_fail_all.csv")
    with pl.Config(tbl_rows=60, tbl_cols=20, tbl_width_chars=220):
        print(df.filter(pl.col("cost") == "base"))
    print("->", out / "pass_fail_all.csv")


if __name__ == "__main__":
    main()
