"""Before vs after sleeves.combined.hy_month (Nile 2026-12-08, decision 1): the combined book, its
correlations and contributions, HY's monthly pass/fail and the rule study. Before: the outputs
saved before the rerun (reports/universe_report/_substitute_before_hy_month_fix/,
reports/experiments/rule_study/_substitute_before_hy_month_fix/). Writes
reports/universe_report/substitute/hy_month_fix_before_after.md.

    uv run python scripts/compare_hy_month_fix.py
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
UR = ROOT / "reports" / "universe_report"
RS = ROOT / "reports" / "experiments" / "rule_study"
BEFORE, AFTER = UR / "_substitute_before_hy_month_fix", UR / "substitute"
RS_BEFORE, RS_AFTER = RS / "_substitute_before_hy_month_fix", RS / "substitute"


def md(df: pl.DataFrame) -> list[str]:
    def f(v: object) -> str:
        return "-" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))
    return (["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
            + ["| " + " | ".join(f(v) for v in r) + " |" for r in df.iter_rows()])


def side(a: pl.DataFrame, b: pl.DataFrame, key: list[str], cols: list[str]) -> pl.DataFrame:
    j = a.select(*key, *cols).join(b.select(*key, *cols), on=key, suffix="_after")
    return j.rename({c: f"{c}_before" for c in cols}).select(
        *key, *[x for c in cols for x in (f"{c}_before", f"{c}_after")])


def main() -> None:
    L = ["# HY monthly series: before vs after the fix (sleeves.combined.hy_month)", "",
         "Before: HY's weekly returns bucketed by decision date (one month early). After: HY's "
         "weekly weights applied to daily LF98TRUU returns, compounded by calendar month. "
         "Everything else unchanged.", ""]
    cb = side(pl.read_csv(BEFORE / "combined.csv"), pl.read_csv(AFTER / "combined.csv"),
              ["book", "window", "cost"], ["ann_return", "ann_vol", "sharpe", "max_drawdown"])
    L += ["## Combined book", ""] + md(cb.filter(pl.col("book") == "combined")) + [""]
    for name in ("correlations", "contributions"):
        a, b = pl.read_csv(BEFORE / f"{name}.csv"), pl.read_csv(AFTER / f"{name}.csv")
        cols = [c for c in a.columns if c != "sleeve"]
        L += [f"## {name.capitalize()}", ""] + md(side(a, b, ["sleeve"], cols)) + [""]
    pf = side(pl.read_csv(BEFORE / "pass_fail_all.csv"), pl.read_csv(AFTER / "pass_fail_all.csv"),
              ["book", "window", "cost"], ["months", "B_ann_return", "B_sharpe", "beats_spy",
                                           "beats_6040"])
    L += ["## Pass/fail, HY and the combined book (10 bp)", ""] + md(pf.filter(
        pl.col("book").is_in(["hy", "combined"]) & (pl.col("cost") == "base"))) + [""]
    key = ["book", "variant", "window", "cost"]
    ra = pl.read_csv(RS_BEFORE / "comparison.csv").filter(pl.col("variant") != "blocked")
    rb = pl.read_csv(RS_AFTER / "comparison.csv").filter(pl.col("variant") != "blocked")
    rule = side(ra, rb, key, ["sharpe", "deflated_sharpe", "trials"])
    other = rule.filter(pl.col("book") != "combined")
    diff = float((other["sharpe_before"] - other["sharpe_after"]).abs().max())
    L += ["## Rule study", "",
          f"Sleeve rows (every book but combined): largest Sharpe change {diff:.1e} (the "
          "sorted turnover sum of 2026-12-08 moves turnover in the last bit; returns are "
          "identical). Deflated Sharpe can move: the ledger now holds only this run's trials.",
          "",
          "Combined book, test window, 10 bp:", ""] + md(rule.filter(
              (pl.col("book") == "combined") & (pl.col("window") == "test")
              & (pl.col("cost") == "base_cost"))) + [""]
    out = AFTER / "hy_month_fix_before_after.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("->", out)


if __name__ == "__main__":
    main()
