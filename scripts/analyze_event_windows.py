"""How stocks move after earnings news, and which window our signals predict. No LLM, no network.

    uv run --env-file .env python scripts/analyze_event_windows.py

Reads the event table, prices and the saved 2024 agent runs; recomputes quant v4. Writes
reports/event_windows.md. Holdout-year events are excluded and no window reads into the
holdout year (rule 2). Descriptive: nothing is fit except quant v4 (calibration only, as in
its own report). Pick a trading window on calibration years, then check it on test years.
"""

from __future__ import annotations

import argparse
import json
from math import sqrt
from pathlib import Path

import polars as pl

from tc.analysis.event_windows import WINDOW_DAYS, WINDOWS, build_window_table
from tc.audit.ic import ic_ci
from tc.backtest.quant_v2 import load_features
from tc.backtest.quant_v4 import quant_v4_signal, v3_inputs
from tc.config import Config, startup
from tc.control.pipeline import load_events
from tc.data.store import read_dataset
from tc.events.build import TRADING_DAYS_PER_YEAR

LATER = [w for w in WINDOWS if w != "gap"]
LABEL = {"gap": "Gap (close -> open)", "day0": "Day 0 (open -> close)", "day1": "Day 1",
         "d2_5": "Days 2-5", "d6_20": "Days 6-20", "d21_60": "Days 21-60"}


def _f(v: float | None, pct: bool = False, sign: bool = True) -> str:
    if v is None:
        return "n/a"
    if pct:
        return f"{v:+.2%}" if sign else f"{v:.2%}"
    return f"{v:+.3f}" if sign else f"{v:.3f}"


def _t(values: pl.Series) -> tuple[int, float | None, float | None]:
    v = values.drop_nulls()
    n = v.len()
    if n < 3:
        return n, None, None
    m, sd = float(v.mean()), float(v.std())
    return n, m, None if sd == 0 else m / (sd / sqrt(n))


def volatility_rows(df: pl.DataFrame) -> list[str]:
    # ewma_vol is annualized (tc.events.build); back to a daily figure
    normal = float(df["ewma_vol"].drop_nulls().median()) / sqrt(TRADING_DAYS_PER_YEAR)
    lines = [f"Normal daily volatility (median EWMA before each event, de-annualized): "
             f"{normal:.2%}.", "",
             "| Window | Events | Std of excess return | Per trading day | x normal day |",
             "|---|---|---|---|---|"]
    for w in WINDOWS:
        v = df[f"{w}_xs"].drop_nulls()
        sd = float(v.std())
        per_day = sd / sqrt(WINDOW_DAYS[w])
        lines.append(f"| {LABEL[w]} | {v.len()} | {sd:.2%} | {per_day:.2%} "
                     f"| {per_day / normal:.1f}x |")
    return lines


def macro_rows(df: pl.DataFrame) -> list[str]:
    lines = ["| Window | Corr(stock, SPY) | Variance explained by market (beta) "
             "| Mean raw | Mean minus SPY | Mean minus beta x SPY |",
             "|---|---|---|---|---|---|"]
    for w in WINDOWS:
        sub = df.select(f"{w}_raw", f"{w}_spy", f"{w}_xb", f"{w}_xs").drop_nulls()
        corr = sub.select(pl.corr(f"{w}_raw", f"{w}_spy")).item()
        share = 1 - float(sub[f"{w}_xb"].var()) / float(sub[f"{w}_raw"].var())
        raw, xs, xb = (sub[f"{w}_{k}"].mean() for k in ("raw", "xs", "xb"))
        lines.append(f"| {LABEL[w]} | {_f(corr)} | {share:.0%} | {_f(raw, True)} "
                     f"| {_f(xs, True)} | {_f(xb, True)} |")
    return lines


def path_rows(df: pl.DataFrame, group: str, label: str) -> list[str]:
    head = " | ".join(LABEL[w] for w in WINDOWS)
    lines = [f"| {label} | Events | {head} |", "|---|---|" + "---|" * len(WINDOWS)]
    for (g,), part in sorted(df.drop_nulls(group).group_by([group]), key=lambda t: str(t[0])):
        cells = []
        for w in WINDOWS:
            n, m, t = _t(part[f"{w}_xs"])
            cells.append("n/a" if m is None else f"{m:+.2%} (t={t:+.1f})")
        lines.append(f"| {g} | {part.height} | {' | '.join(cells)} |")
    return lines


def ic_table(df: pl.DataFrame, signals: list[tuple[str, str]], cfg: Config,
             title_rows: list[tuple[str, pl.Expr]]) -> list[str]:
    q = cfg.quant_v4
    head = " | ".join(LABEL[w] for w in LATER)
    lines = [f"| Signal | Years | {head} |", "|---|---|" + "---|" * len(LATER)]
    for col, name in signals:
        for years, cond in title_rows:
            part = df.filter(cond)
            if part[col].drop_nulls().len() < 10:
                continue
            cells = []
            for w in LATER:
                n, ic, lo, hi = ic_ci(part, col, f"{w}_xs", q.bootstrap_resamples, q.seed)
                star = "" if ic is None or lo is None or hi is None or lo <= 0 <= hi else " *"
                cells.append("n/a" if ic is None else f"{ic:+.3f} [{lo:+.2f}, {hi:+.2f}]{star}")
            lines.append(f"| {name} | {years} (n~{part[col].drop_nulls().len()}) "
                         f"| {' | '.join(cells)} |")
    return lines


def follow_gap_rows(df: pl.DataFrame, periods: list[tuple[str, pl.Expr]]) -> list[str]:
    lines = ["| Years | Window | Trades | Mean return per trade | t | Hit rate |",
             "|---|---|---|---|---|---|"]
    for years, cond in periods:
        part = df.filter(cond & pl.col("gap_xs").is_not_null() & (pl.col("gap_xs") != 0))
        for w in LATER:
            pnl = (pl.col("gap_xs").sign() * pl.col(f"{w}_xs")).alias("pnl")
            sub = part.select(pnl).drop_nulls()
            n, m, t = _t(sub["pnl"])
            hit = None if n == 0 else float((sub["pnl"] > 0).mean())
            lines.append(f"| {years} | {LABEL[w]} | {n} | {_f(m, True)} | {_f(t)} "
                         f"| {_f(hit, True, sign=False)} |")
    return lines


def agent_scores(path: Path, variant: str) -> pl.DataFrame:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r.get("variant") == variant and r["output"]:
            rows.append({"accession": r["accession"], "agent": r["output"]["score"]})
    return pl.DataFrame(rows, schema={"accession": pl.String, "agent": pl.Float64})


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    args = p.parse_args()
    cfg, _ = startup(args.config)
    w = cfg.calibration_window
    if w is None:
        raise ValueError("calibration_window is null")
    events = load_events(cfg).filter(~pl.col("holdout") & pl.col("exclude_reason").is_null())
    prices = read_dataset(cfg.paths.data_dir, "prices")
    if prices is None:
        raise FileNotFoundError("no prices dataset")
    windows = build_window_table(events, prices, cfg.universe.benchmark, cfg.holdout_year)
    v4, _ = quant_v4_signal(v3_inputs(events, load_features(cfg, events), cfg), cfg, "v4")
    agent_path = cfg.paths.reports_dir / "agentic_arm_2024_unmasked_runs.jsonl"
    agent = agent_scores(agent_path, "unmasked") if agent_path.exists() else None
    df = (events.join(windows, on="accession", how="left")
          .join(v4.select("accession", pl.col("signal").alias("quant_v4")), on="accession",
                how="left"))
    if agent is not None:
        df = df.join(agent, on="accession", how="left")
    eps_beat = pl.col("eps_actual") > pl.col("eps_estimated")
    rev_beat = pl.col("revenue_actual") > pl.col("revenue_estimated")
    df = df.with_columns(
        pl.when(pl.col("gap_xs") > 0).then(pl.lit("gap up")).when(pl.col("gap_xs") < 0)
        .then(pl.lit("gap down")).alias("gap_dir"),
        pl.when(eps_beat & rev_beat).then(pl.lit("double beat"))
        .when(eps_beat).then(pl.lit("EPS beat, revenue miss"))
        .when(rev_beat).then(pl.lit("EPS miss, revenue beat"))
        .when(pl.col("eps_actual").is_not_null() & pl.col("revenue_actual").is_not_null())
        .then(pl.lit("double miss")).alias("case"),
        pl.when(pl.col("gap_xs").abs() >= pl.col("gap_xs").abs().quantile(0.8))
        .then(pl.lit("big gap (top 20%)")).otherwise(pl.lit("normal gap")).alias("gap_size"),
    )
    cal = pl.col("decision_ts").dt.date().is_between(w.start, w.end)
    test = ~cal
    sealed = sum(df[f"{x}_xs"].null_count() for x in WINDOWS)
    signals = [("gap_xs", "Gap itself (known at the open)"), ("sue", "EPS surprise (SUE)"),
               ("rev_surprise", "Revenue surprise"), ("quant_v4", "Quant v4")]
    text = "\n".join([
        "# How stocks move after earnings (13 names, 2015-2024)", "",
        f"Events: {df.height} (holdout year excluded). Window values left null, mostly windows "
        f"reaching into {cfg.holdout_year} or past the data: {sealed}. Daily bars only: the "
        "gap is close before the release to the decision-day open; nothing intraday.", "",
        "Returns are excess over SPY unless stated. t = mean / standard error: |t| above about "
        "2 is unlikely to be chance. IC brackets are 95% bootstrap intervals; * = excludes 0.", "",
        "## 1. How volatile is each window?", "", *volatility_rows(df), "",
        "## 2. How much of the move is the market (macro)?", "",
        "Variance explained = 1 - var(stock minus beta x SPY) / var(stock). Beta from the 250 "
        "trading days before each event.", "", *macro_rows(df), "",
        "## 3. What happens after the news? Average excess return by window", "",
        *path_rows(df, "gap_dir", "Gap direction"), "",
        *path_rows(df, "case", "Beat/miss case"), "",
        *path_rows(df, "gap_size", "Gap size"), "",
        "## 4. Does the gap continue or reverse?", "",
        "IC of the gap with each later window. Positive = continuation (momentum), negative = "
        "reversal.", "",
        *ic_table(df, [("gap_xs", "Gap")], cfg,
                  [("calibration 2016-19", cal), ("test years", test)]), "",
        "## 5. Which window do our signals predict?", "",
        "Everything after the gap is tradable from the decision-time open.", "",
        *ic_table(df, signals, cfg, [("calibration 2016-19", cal), ("test years", test)]), "",
        *(ic_table(df, [("agent", "LLM agent (unmasked)")], cfg,
                   [("2024", pl.col("decision_ts").dt.year() == 2024)])
          if agent is not None else []), "",
        "## 6. A simple rule: trade in the direction of the gap", "",
        "Long if the stock gapped up vs SPY, short if down, entered at the decision-day open "
        "(day 0) or at the close of the previous window. No costs.", "",
        *follow_gap_rows(df, [("calibration 2016-19", cal), ("test years", test)]), "",
    ])
    out = cfg.paths.reports_dir / "event_windows.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
