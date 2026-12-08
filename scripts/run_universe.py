"""B5: versions A and B per sleeve, the combined book, pass/fail, contributions and correlations
(derived results only). Writes reports/universe_report/{a_vs_b,combined,pass_fail,
correlations,contributions}.csv and run.json.

    uv run python scripts/run_universe.py [--tag substitute]

Version B: each sleeve's quant agents through the LangGraph graph (base rules). Version A: the
sleeve's benchmark (sleeves.benchmarks.*; equity: "equal-weight (market cap pending)", equal
weight over the same investable set until CUR_MKT_CAP arrives from Bloomberg).
Metrics per window (fit, test, final) at evaluation.costs_bp and costs_bp_stress for B; A is
reported gross (benchmark rebalancing costs not modelled). Pass/fail: equity and the combined
book by base_book.must_beat_spy_return_and_sharpe against SPY; HY by book_builder.H.pass_test
(block bootstrap of the Sharpe difference vs 100% HY).
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

import decisions
from tc.agents.sleeves import windows
from tc.control.event_graph import Rules
from tc.experiments.books import DATA, BookDataMissingError, get_book, to_monthly
from tc.experiments.evaluate import beats, contributions, correlations
from tc.experiments.metrics import series_stats
from tc.portfolio.engine import block_bootstrap_p

ROOT = Path(__file__).resolve().parents[1]
SLEEVES = ("equity", "hy", "us_rates", "intl_bonds", "fx", "commodities")
# Nile 2026-12-08 (decision 3): equity version A is equal weight until CUR_MKT_CAP arrives
A_LABEL = {"equity": "equal-weight (market cap pending)"}
KEEP = ("ann_return", "ann_vol", "sharpe", "max_drawdown", "turnover_per_year", "trades")


def win(df: pl.DataFrame, w: tuple[date, date]) -> pl.DataFrame:
    return df.filter((pl.col("date") >= w[0]) & (pl.col("date") <= w[1]))


def stats(df: pl.DataFrame, periods: int, bp: float) -> dict:
    t = df["turnover"].to_numpy() if "turnover" in df.columns else np.zeros(df.height)
    st = series_stats(df["ret"].to_numpy(), t, periods, bp)
    return {k: st.get(k) for k in KEEP}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tag", default="substitute")
    p.add_argument("--out", type=Path, default=ROOT / "reports" / "universe_report")
    a = p.parse_args()
    out = a.out / a.tag
    out.mkdir(parents=True, exist_ok=True)
    bp = float(decisions.get("evaluation.costs_bp"))
    bp_s = float(decisions.get("evaluation.costs_bp_stress"))
    rows, b_series, blocked = [], {}, {}
    for s in SLEEVES:
        book = get_book(s)
        try:
            rb = book.returns(Rules())
        except BookDataMissingError as exc:
            blocked[s] = str(exc)
            continue
        ra = pl.read_parquet(DATA / s / "benchmark.parquet")
        b_series[s] = rb
        for wname, w in book.windows().items():
            for cost, c in (("base", bp), ("stress", bp_s)):
                rows.append({"sleeve": s, "version": "B", "window": wname, "cost": cost,
                             **stats(win(rb, w), book.periods_per_year, c)})
            rows.append({"sleeve": s, "version": "A", "a_label": A_LABEL.get(s),
                         "window": wname, "cost": "gross",
                         **stats(win(ra, w), book.periods_per_year, 0.0)})
            if s == "hy":
                rows.append({"sleeve": s, "version": "A 60/40", "window": wname,
                             "cost": "gross", **stats(win(ra.select("date", pl.col("ret_6040")
                                                               .alias("ret")), w), 52, 0.0)})
    pl.DataFrame(rows).write_csv(out / "a_vs_b.csv")
    # combined book
    comb_book = get_book("combined")
    comb_book.members = tuple(m for m in comb_book.members if m in b_series)
    from tc.agents.sleeves import MACRO, combine
    mon = {m: to_monthly(m, b_series[m]) for m in comb_book.members}
    comb = combine(mon, scaled=tuple(m for m in comb_book.members if m in MACRO))
    comb.write_parquet(out / "combined_returns.parquet")
    bench = pl.read_parquet(DATA / "combined" / "benchmark.parquet")
    crow, pf = [], []
    for wname, w in windows("other").items():
        cb = win(comb, w)
        for cost, c in (("base", bp), ("stress", bp_s)):
            cs = stats(cb, 12, c)
            crow.append({"book": "combined", "window": wname, "cost": cost, **cs})
            for bn in ("spy", "sixty_forty"):
                bs = stats(win(bench.select("date", pl.col(bn).alias("ret")), w), 12, 0.0)
                if cost == "base":
                    crow.append({"book": bn, "window": wname, "cost": "gross", **bs})
            spy = stats(win(bench.select("date", pl.col("spy").alias("ret")), w), 12, 0.0)
            pf.append({"book": "combined", "window": wname, "cost": cost,
                       "beats_spy_return_and_sharpe": beats(cs, spy)})
            if "equity" in b_series:
                es = stats(win(b_series["equity"], w), 12, c)
                pf.append({"book": "equity B", "window": wname, "cost": cost,
                           "beats_spy_return_and_sharpe": beats(es, spy)})
    if "hy" in b_series:
        pt = decisions.get("book_builder.H.pass_test")
        ra = pl.read_parquet(DATA / "hy" / "benchmark.parquet")
        for wname, w in windows("hy").items():
            j = win(b_series["hy"], w).join(win(ra, w), on="date", suffix="_a")
            if j.height < 2 * int(pt["block_weeks"]):
                continue
            diff, pval = block_bootstrap_p(j["ret"].to_numpy(), j["ret_a"].to_numpy(),
                                           int(pt["block_weeks"]), int(pt["n_boot"]),
                                           int(pt["seed"]), 52)
            pf.append({"book": "hy B vs A1", "window": wname, "cost": "base",
                       "sharpe_diff": diff, "p": pval, "pass": pval <= float(pt["p_max"])})
    pl.DataFrame(crow).write_csv(out / "combined.csv")
    pl.DataFrame(pf, infer_schema_length=None).write_csv(out / "pass_fail.csv")
    wcols = [c for c in comb.columns if c.startswith("w_")]
    weights = comb.select("date", *[pl.col(c).alias(c[2:]) for c in wcols])
    rets = None
    for m, d in mon.items():
        x = d.select("date", pl.col("ret").alias(m))
        rets = x if rets is None else rets.join(x, on="date", how="inner")
    rets = rets.join(weights.select("date"), on="date", how="inner")
    correlations(rets).write_csv(out / "correlations.csv")
    contributions(weights.join(rets.select("date"), on="date"), rets).write_csv(
        out / "contributions.csv")
    (out / "run.json").write_text(json.dumps({
        "tag": a.tag, "blocked": blocked, "members": list(comb_book.members),
        "confirm_keys_read": sorted(decisions.CONFIRM_READ)}, indent=1))
    with pl.Config(tbl_rows=200, tbl_cols=12, tbl_width_chars=180):
        print(pl.read_csv(out / "a_vs_b.csv").filter(pl.col("cost") != "stress"))
        print(pl.read_csv(out / "combined.csv"))
        print(pl.read_csv(out / "pass_fail.csv"))
    print("blocked:", blocked)


if __name__ == "__main__":
    main()
