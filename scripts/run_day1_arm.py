"""Day-1 arm and IC by target window. No LLM, no network: saved agent runs only.

    uv run --env-file .env python scripts/run_day1_arm.py

Writes reports/day1_arm.md: (1) each signal's IC against the gap, day 0 and day 1, so the
effect of switching target is visible; (2) day-1 trades for each rule, by period, net of costs.
The agent rows use the saved 2024 runs, so every rule is also shown on those same events.
2024 is likely before the model's training cutoff: agent figures are an upper bound.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import polars as pl

from tc.analysis.day1 import RET, RULES, agent_scores, trade_stats
from tc.analysis.event_windows import build_window_table
from tc.audit.ic import ic_ci
from tc.backtest.quant_v2 import load_features
from tc.backtest.quant_v4 import quant_v4_signal, v3_inputs
from tc.config import Config, startup
from tc.control.pipeline import load_events
from tc.data.store import read_dataset

TARGETS = [("gap_xs", "Gap (not tradable)"), ("day0_xs", "Day 0"), (RET, "Day 1")]
SIGNALS = [("gap_xs", "Gap direction"), ("quant_v4", "Quant v4"),
           ("agent", "LLM agent (2024)"), ("investigator", "Investigator (2024)")]


def _f(v: float | None, pct: bool = False) -> str:
    if v is None:
        return "n/a"
    return f"{v:+.2%}" if pct else f"{v:+.2f}"


def ic_rows(df: pl.DataFrame, cfg: Config) -> list[str]:
    q = cfg.quant_v4
    head = " | ".join(label for _, label in TARGETS)
    lines = [f"| Signal | Events | {head} |", "|---|---|" + "---|" * len(TARGETS)]
    for col, label in SIGNALS:
        if col not in df.columns or df[col].drop_nulls().len() < 10:
            continue
        cells = []
        for target, _ in TARGETS:
            if target == col:
                cells.append("(itself)")
                continue
            n, ic, lo, hi = ic_ci(df, col, target, q.bootstrap_resamples, q.seed)
            cells.append("n/a" if ic is None else f"{ic:+.3f} [{lo:+.2f}, {hi:+.2f}]")
        lines.append(f"| {label} | {df[col].drop_nulls().len()} | {' | '.join(cells)} |")
    return lines


def trade_rows(df: pl.DataFrame, periods: list[tuple[str, pl.Expr]], rules: list[str],
               costs: list[float]) -> list[str]:
    lines = ["| Period | Rule | Round-trip cost | Trades | Mean net per trade | t | Hit rate "
             "| Sum of net returns |", "|---|---|---|---|---|---|---|---|"]
    for label, cond in periods:
        part = df.filter(cond)
        for rule in rules:
            for cost in costs:
                s = trade_stats(part, rule, cost)
                if s.trades == 0:
                    continue
                lines.append(
                    f"| {label} | {RULES[rule][0]} | {cost:.2%} | {s.trades} of {s.events} "
                    f"| {_f(s.mean_net, True)} | {_f(s.t)} "
                    f"| {'n/a' if s.hit is None else f'{s.hit:.0%}'} | {_f(s.total_net, True)} |"
                )
    return lines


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
    df = (events.select("symbol", "accession", "decision_ts")
          .join(windows, on="accession", how="left")
          .join(v4.select("accession", pl.col("signal").alias("quant_v4")), on="accession",
                how="left"))
    reports = cfg.paths.reports_dir
    for path, variant, name in (
        (reports / "agentic_arm_2024_unmasked_runs.jsonl", "unmasked", "agent"),
        (reports / "investigator_2024_runs.jsonl", None, "investigator"),
    ):
        if path.exists():
            df = df.join(agent_scores(path, variant).rename({"agent": name}), on="accession",
                         how="left")
    one_way = cfg.costs_bp.large_cap / 1e4
    costs = [2 * one_way, 4 * one_way]
    cal = pl.col("decision_ts").dt.date().is_between(w.start, w.end)
    y2024 = pl.col("decision_ts").dt.year() == 2024
    with_agent = y2024 & pl.col("agent").is_not_null()
    text = "\n".join([
        "# Day-1 arm: follow the news one more day", "",
        "Enter at the decision-day close, exit at the next close, return in excess of SPY. "
        "Equal-size trades, direction only. Costs: "
        f"{costs[0]:.2%} round trip ({cfg.costs_bp.large_cap:g} bp each way, all 13 are "
        f"large caps), and {costs[1]:.2%} as a stress case. No 2025 data is read.", "",
        "## 1. IC by target window", "",
        "Same signals, scored against three different returns. All events with the signal; "
        "the agent and investigator exist for 2024 only. Brackets: 95% bootstrap interval.", "",
        "All years (quant v4's calibration years 2016-19 are in-sample):", "",
        *ic_rows(df, cfg), "",
        "2024 only, the agent's events:", "",
        *ic_rows(df.filter(with_agent), cfg), "",
        "## 2. Day-1 trades by rule", "",
        "Calibration and test years (gap and quant rules; no agent scores outside 2024):", "",
        *trade_rows(df, [("calibration 2016-19", cal), ("test years", ~cal)],
                    ["gap", "quant", "gap_quant"], costs), "",
        "2024, the same events for every rule:", "",
        *trade_rows(df.filter(with_agent), [("2024", pl.lit(True))],
                    ["gap", "agent", "gap_agent", "quant", "gap_quant"], costs), "",
    ])
    out = reports / "day1_arm.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
