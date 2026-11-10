"""LLM capability audit: what the agent can and cannot do, from saved runs. No LLM calls.

    uv run --env-file .env python scripts/llm_capability_audit.py [--year 2024]

Writes reports/llm_capability_audit.md. Every number is recomputed from the saved run trails,
the event table and prices, so the report can be rerun as more years or post-cutoff events
are scored. It complements the Auditor (which measures memorization): this report measures
what the scores are worth, and whether any of it is tradable from the decision-time open.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import polars as pl

from tc.analysis.day1 import agent_scores
from tc.analysis.event_windows import build_window_table
from tc.audit.ic import ic_ci
from tc.backtest.quant_v2 import load_features
from tc.backtest.quant_v4 import quant_v4_signal, v3_inputs
from tc.config import Config, startup
from tc.control.pipeline import load_events
from tc.data.store import read_dataset

WINDOWS = [("gap_xs", "Gap (not tradable)"), ("w_1d", "Gap + day 0"),
           ("w_3d", "3-day (gap + day 0 + day 1)"), ("day0_xs", "Day 0 (tradable)"),
           ("day1_xs", "Day 1 (tradable)")]


def _ci(df: pl.DataFrame, sig: str, ret: str, cfg: Config) -> tuple[float | None, str]:
    q = cfg.quant_v4
    n, ic, lo, hi = ic_ci(df, sig, ret, q.bootstrap_resamples, q.seed)
    if ic is None or lo is None or hi is None:
        return None, f"n/a (n={n})"
    star = " *" if not lo <= 0 <= hi else ""
    return ic, f"{ic:+.2f} [{lo:+.2f}, {hi:+.2f}]{star}"


def ic_table(df: pl.DataFrame, signals: list[tuple[str, str]], cfg: Config) -> list[str]:
    head = " | ".join(label for _, label in WINDOWS)
    lines = [f"| Signal | Events | {head} |", "|---|---|" + "---|" * len(WINDOWS)]
    for col, label in signals:
        if col not in df.columns or df[col].drop_nulls().len() < 10:
            continue
        cells = [_ci(df, col, w, cfg)[1] for w, _ in WINDOWS]
        lines.append(f"| {label} | {df[col].drop_nulls().len()} | {' | '.join(cells)} |")
    return lines


def extraction(path: Path, events: pl.DataFrame) -> tuple[list[str], dict[str, int]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r.get("variant") == "unmasked" and r["output"]:
            rows.append({"accession": r["accession"], "eps_llm": r["output"]["eps_actual"],
                         "rev_llm": r["output"]["revenue_actual"]})
    x = pl.DataFrame(rows).join(events.select(
        "accession", "symbol", "decision_ts", "eps_actual", "eps_estimated",
        "revenue_actual", "revenue_estimated"), on="accession").drop_nulls()
    eps_ok = (x["eps_llm"] > x["eps_estimated"]) == (x["eps_actual"] > x["eps_estimated"])
    rev_ok = ((x["rev_llm"] > x["revenue_estimated"])
              == (x["revenue_actual"] > x["revenue_estimated"]))
    bad = x.filter(~eps_ok).select("symbol", "decision_ts", "eps_llm", "eps_actual",
                                   "eps_estimated")
    lines = ["| Event | Agent's EPS | Consensus-basis actual | Consensus |", "|---|---|---|---|"]
    lines += [f"| {s} {d:%Y-%m-%d} | {a:.2f} | {b:.2f} | {c:.2f} |" for s, d, a, b, c in
              bad.iter_rows()]
    return lines, {"n": x.height, "eps_ok": int(eps_ok.sum()), "rev_ok": int(rev_ok.sum())}


def tool_use(reports: Path) -> list[str]:
    def load(path: Path, variant: str | None) -> dict[str, tuple[float, int]]:
        out = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if (variant is None or r.get("variant") == variant) and r["output"]:
                out[r["accession"]] = (r["output"]["score"], len(r.get("tool_calls") or []))
        return out
    trail = reports / "agentic_arm_2024_unmasked_runs.jsonl"
    variants = {"Plain agent (model chooses tools)": load(trail, "unmasked"),
                "All-tools (code calls every tool)": load(trail, "full")}
    inv = reports / "investigator_2024_runs.jsonl"
    if inv.exists():
        variants["Investigator (must digest, then investigate)"] = load(inv, None)
    base = variants["Plain agent (model chooses tools)"]
    lines = ["| Variant | Scored | Tool calls per event | Rank agreement with plain agent "
             "| Same direction as plain agent |", "|---|---|---|---|---|"]
    for name, v in variants.items():
        common = [k for k in v if k in base]
        df = pl.DataFrame({"a": [base[k][0] for k in common], "b": [v[k][0] for k in common]})
        rho = df.select(pl.corr("a", "b", method="spearman")).item()
        same = int(((df["a"] > 0) == (df["b"] > 0)).sum())
        calls = sum(c for _, c in v.values()) / len(v)
        lines.append(f"| {name} | {len(v)} | {calls:.1f} | {rho:+.2f} | {same} of {len(common)} |")
    return lines


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--year", type=int, default=2024)
    args = p.parse_args()
    cfg, _ = startup(args.config)
    reports = cfg.paths.reports_dir
    events = load_events(cfg).filter(~pl.col("holdout") & pl.col("exclude_reason").is_null())
    prices = read_dataset(cfg.paths.data_dir, "prices")
    if prices is None:
        raise FileNotFoundError("no prices dataset")
    win = build_window_table(events, prices, cfg.universe.benchmark, cfg.holdout_year)
    v4, _ = quant_v4_signal(v3_inputs(events, load_features(cfg, events), cfg), cfg, "v4")
    eps_b = (pl.col("eps_actual") > pl.col("eps_estimated")).cast(pl.Float64) * 2 - 1
    rev_b = (pl.col("revenue_actual") > pl.col("revenue_estimated")).cast(pl.Float64) * 2 - 1
    df = (events.join(win, on="accession", how="left")
          .join(v4.select("accession", pl.col("signal").alias("quant_v4")), on="accession",
                how="left")
          .with_columns((eps_b + rev_b).alias("beat_miss"),
                        (pl.col("gap_xs") + pl.col("day0_xs")).alias("w_1d"),
                        (pl.col("gap_xs") + pl.col("day0_xs") + pl.col("day1_xs"))
                        .alias("w_3d")))
    trail = reports / f"agentic_arm_{args.year}_unmasked_runs.jsonl"
    for path, variant, name in ((trail, "unmasked", "agent"), (trail, "full", "all_tools"),
                                (reports / f"investigator_{args.year}_runs.jsonl", None,
                                 "investigator")):
        if path.exists():
            df = df.join(agent_scores(path, variant).rename({"agent": name}), on="accession",
                         how="left")
    year = df.filter((pl.col("decision_ts").dt.year() == args.year) & pl.col("agent").is_not_null())
    signals = [("agent", "LLM agent"), ("investigator", "Investigator"),
               ("all_tools", "All-tools"), ("beat_miss", "Beat/miss score (no LLM)"),
               ("quant_v4", "Quant v4 (no LLM)")]
    gap_ic, _ = _ci(year, "agent", "gap_xs", cfg)
    day0_ic, _ = _ci(year, "agent", "day0_xs", cfg)
    day1_ic, _ = _ci(year, "agent", "day1_xs", cfg)
    bm_ic, _ = _ci(year, "beat_miss", "gap_xs", cfg)
    beats = year.filter(pl.col("beat_miss") == 2)
    beat_ic, beat_txt = _ci(beats, "agent", "gap_xs", cfg)
    mix = year.group_by("beat_miss").len().sort("beat_miss")
    mix_txt = ", ".join(f"{ {-2.0: 'double miss', 0.0: 'mixed', 2.0: 'double beat'}[g]}: {n}"
                        for g, n in mix.iter_rows())
    ext_lines, ext = extraction(trail, events)
    text = "\n".join([
        f"# LLM capability audit ({args.year}, {year.height} events)", "",
        "What the LLM agent's scores are worth, recomputed from saved runs. IC = Spearman rank "
        "correlation of score with the stock's return minus SPY; brackets are 95% bootstrap "
        "intervals; * = the interval excludes 0. "
        f"{args.year} is likely before the model's training cutoff, so every LLM number here "
        "is an upper bound: skill and memory of the outcome look the same until post-cutoff "
        "events are scored.", "",
        "## Findings", "",
        f"1. **Reads the news well.** IC against the overnight gap: {gap_ic:+.2f}, against "
        f"{bm_ic:+.2f} for a simple beat/miss score.",
        f"2. **Ranks beats against each other.** Within the {beats.height} double beats, where "
        f"a beat/miss rule scores every event the same, the agent's IC is {beat_txt}. This is "
        "its clearest value over a formula.",
        f"3. **No tradable edge from the open.** IC against day 0: {day0_ic:+.2f}; against "
        f"day 1: {day1_ic:+.2f}. By the decision-time open the market has priced what the "
        "agent reads. The small day-1 follow-through that does exist is predicted by the "
        "plain beat/miss score and quant v4 (section 1), not by the LLM, and only from the "
        "day-0 close. See reports/day1_arm.md and reports/portfolio.md.",
        f"4. **Extracts beat/miss mostly right:** EPS {ext['eps_ok']} of {ext['n']}, revenue "
        f"{ext['rev_ok']} of {ext['n']}. EPS errors are GAAP vs adjusted mix-ups.",
        "5. **More tool use did not help.** The variants mostly give the same ranking; the "
        "tools retrieve past earnings and returns, which carry little signal.", "",
        "## 1. IC by return window", "",
        f"Same {year.height} events for every signal. The gap and 3-day window measure "
        "understanding of the news; day 0 and day 1 are what a trade at the open can earn.", "",
        *ic_table(year, signals, cfg), "",
        "All test years, no LLM (2015 and 2020 onward):", "",
        *ic_table(df.filter(~pl.col("decision_ts").dt.date().is_between(
            cfg.calibration_window.start, cfg.calibration_window.end))
            if cfg.calibration_window else df,
            [("beat_miss", "Beat/miss score"), ("quant_v4", "Quant v4")], cfg), "",
        "## 2. Beyond beat/miss", "",
        f"Mix in {args.year}: {mix_txt}. When nearly every company beats, beat/miss cannot "
        "tell events apart; the question is how good each beat is.", "",
        "| Events | Agent IC vs the gap |", "|---|---|",
        f"| All {year.height} | {_ci(year, 'agent', 'gap_xs', cfg)[1]} |",
        f"| Double beats only ({beats.height}) | {beat_txt} |", "",
        "## 3. Extraction accuracy", "",
        f"The agent's own EPS and revenue, compared with consensus, give the same beat/miss "
        f"call as FMP's consensus-basis actuals for EPS on {ext['eps_ok']} of {ext['n']} events "
        f"and revenue on {ext['rev_ok']} of {ext['n']}. EPS disagreements:", "",
        *ext_lines, "",
        "Planned fix: extract GAAP and adjusted EPS separately and compare like with like.", "",
        "## 4. Tool use", "", *tool_use(reports), "",
        "## 5. Tradability: the finding", "",
        "The return every IC above calls 'the gap' runs from the close before the release to "
        "the decision-day open. It happens before the decision time and cannot be traded. "
        "Measured from the open, the agent's IC is about zero on day 0 and day 1, and the "
        "confident-only portfolio does not beat an equal-weight basket of the same companies "
        "on its pre-set holding period (reports/portfolio.md). The agent's skill is "
        "interpreting earnings news; the market interprets it as fast. The one tradable "
        "pattern found, a small day-1 continuation from the day-0 close, comes from beat/miss "
        "and the gap itself, which need no LLM (reports/day1_arm.md).", "",
        "## Caveats", "",
        f"- One year, {year.height} events, 13 large companies chosen with today's knowledge.",
        "- Pre-cutoff: the post-cutoff live window and the 2025 holdout are the real test.",
        "- Several windows and holding periods were examined; a single significant cell can "
        "be chance.", "",
    ])
    out = reports / "llm_capability_audit.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
