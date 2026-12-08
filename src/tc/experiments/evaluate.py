"""B5 evaluation pieces (spec section 4 metrics are in tc.experiments.metrics): placebo,
sleeve contributions and correlations, pass/fail against a benchmark.

- placebo: evaluation.placebo_draws draws; each shuffles the sleeve's evidence across dates
  (each date's cross-section of evidence moves as a block to another date; outcomes stay) and
  reruns the sleeve through the graph. Reported: the actual Sharpe's percentile among draws.
- contributions: each sleeve's weight x return summed over the window (return), and its share
  of the book's variance (risk).
- pass/fail: base_book.must_beat_spy_return_and_sharpe = the book beats the benchmark on
  annualized return AND on Sharpe, per window, at base and stress costs.
"""

from __future__ import annotations

import random
from typing import Any

import numpy as np
import polars as pl

import decisions
from tc.experiments.metrics import series_stats


def shuffle_evidence(panel: pl.DataFrame, cols: list[str], seed: int) -> pl.DataFrame:
    dates = sorted(panel["date"].unique().to_list())
    perm = dates[:]
    random.Random(seed).shuffle(perm)
    src = dict(zip(dates, perm, strict=True))
    key = "ticker" if "ticker" in panel.columns else "instrument"
    ev = panel.select("date", key, *cols).rename({"date": "_src"})
    base = panel.drop(cols).with_columns(pl.col("date").replace_strict(src).alias("_src"))
    return base.join(ev, on=["_src", key], how="left").drop("_src")


def placebo(panel: pl.DataFrame, sleeve: str, rules: Any, windows: dict,  # noqa: ANN401
            periods: int, draws: int | None = None) -> dict[str, Any]:
    """Per window: the actual Sharpe, its percentile among `draws` placebo runs (each draw runs
    the sleeve once through the graph and is scored on every window)."""
    from tc.agents.sleeves import decide, evidence, sleeve_returns
    n = int(decisions.get("evaluation.placebo_draws")) if draws is None else draws
    cols = sorted({s.column for side in evidence(sleeve) for s in side})

    def sharpes(p: pl.DataFrame) -> dict[str, float | None]:
        r = sleeve_returns(p, decide(p, sleeve, rules), sleeve)
        out = {}
        for w, (a, b) in windows.items():
            x = r.filter((pl.col("date") >= a) & (pl.col("date") <= b))
            out[w] = series_stats(x["ret"].to_numpy(), x["turnover"].to_numpy(), periods,
                                  0.0).get("sharpe")
        return out
    return summarize(sharpes(panel), [sharpes(shuffle_evidence(panel, cols, k))
                                      for k in range(n)])


def summarize(actual: dict, sims: list[dict]) -> dict[str, Any]:
    out = {}
    for w, a in actual.items():
        v = [s[w] for s in sims if s[w] is not None]
        out[w] = {"actual_sharpe": a, "draws": len(v),
                  "percentile": float(np.mean([x < a for x in v])) if v and a is not None
                  else None, "placebo_median": float(np.median(v)) if v else None}
    return out


def contributions(weights: pl.DataFrame, returns: pl.DataFrame) -> pl.DataFrame:
    """weights and returns: date + one column per sleeve. Return contribution = sum of w x r;
    risk contribution = w_i cov(r_i, book) / var(book), averaged over the window."""
    names = [c for c in weights.columns if c != "date"]
    w = weights.sort("date").select(names).to_numpy()
    r = returns.sort("date").select(names).to_numpy()
    book = np.nansum(w * r, axis=1)
    var = np.var(book, ddof=1)
    rows = []
    for i, n in enumerate(names):
        cov = np.cov(np.nan_to_num(r[:, i]), book, ddof=1)[0, 1]
        rows.append({"sleeve": n, "return_contribution": float(np.nansum(w[:, i] * r[:, i])),
                     "risk_share": float(np.nanmean(w[:, i]) * cov / var) if var > 0 else None})
    return pl.DataFrame(rows)


def correlations(returns: pl.DataFrame) -> pl.DataFrame:
    names = [c for c in returns.columns if c != "date"]
    m = np.corrcoef(np.nan_to_num(returns.select(names).to_numpy()), rowvar=False)
    return pl.DataFrame({"sleeve": names, **{n: m[:, i] for i, n in enumerate(names)}})


def beats(book: dict[str, float | None], bench: dict[str, float | None]) -> bool | None:
    """base_book.must_beat_spy_return_and_sharpe on one window's stats."""
    if decisions.get("base_book.must_beat_spy_return_and_sharpe") is not True:
        raise ValueError("only the approved pass rule is built")
    vals = [book.get("ann_return"), bench.get("ann_return"), book.get("sharpe"),
            bench.get("sharpe")]
    if any(v is None for v in vals):
        return None
    return bool(vals[0] > vals[1] and vals[2] > vals[3])
