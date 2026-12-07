"""Each model's scores by year and return window, and how alike their errors are (H5).

    uv run python scripts/cross_model_ic.py

Reads every saved trail reports/agentic_arm[_<tag>]_<year>_unmasked_runs.jsonl (variant
"unmasked"; stability repeats are ignored). IC = Spearman correlation of the score with the
stock's move minus SPY, 95% bootstrap interval over events. Windows: the overnight gap (prior
close -> day-0 open, not tradable), day 0 (open -> close) and day 1 (close -> close). 2026 uses
2026 prices only, so nothing reads the sealed 2025. No LLM calls. Writes reports/cross_model_ic.md.
"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

import polars as pl

from tc.config import load_config
from tc.control.pipeline import load_events
from tc.data.store import read_dataset

TRAIL = re.compile(r"agentic_arm(?:_(?P<tag>[a-z0-9.\-]+?))?_(?P<year>20\d\d)_unmasked_runs\.jsonl")
CUTOFF_NOTE = {
    "claude-sonnet-4-6": "reliable to Aug 2025, data to Jan 2026 (published)",
    "deepseek-v3.2": "released Dec 2025; cutoff before 2026",
    "deepseek-v3-0324": "released Mar 2025; cutoff likely mid-2024",
    "qwen3-235b-2507": "released Jul 2025; cutoff before 2026",
    "llama4-scout": "Aug 2024 (published)",
    "gpt-4.1-mini": "Jun 2024 (published)",
    "gemini-2.5-flash": "Jan 2025 (published)",
}
WINDOWS = (("gap_xs", "Gap (not tradable)"), ("day0_xs", "Day 0"), ("day1_xs", "Day 1"))


def windows(prices: pl.DataFrame, spy_symbol: str, holdout_year: int) -> pl.DataFrame:
    """Per symbol and decision day: gap, day-0 and day-1 returns minus SPY. Each year block is
    built from its own prices, and the holdout year is dropped first, so no window bridges it."""
    px = prices.filter(pl.col("date").dt.year() != holdout_year).sort("symbol", "date")
    px = px.with_columns(
        (pl.col("date").dt.year() > holdout_year).alias("_post"))
    px = px.with_columns(
        pl.col("close").shift(1).over("symbol", "_post").alias("prev_close"),
        pl.col("close").shift(-1).over("symbol", "_post").alias("next_close"),
    ).with_columns(
        (pl.col("open") / pl.col("prev_close") - 1).alias("gap"),
        (pl.col("close") / pl.col("open") - 1).alias("day0"),
        (pl.col("next_close") / pl.col("close") - 1).alias("day1"),
    )
    spy = px.filter(pl.col("symbol") == spy_symbol).select(
        "date", pl.col("gap").alias("s_gap"), pl.col("day0").alias("s_day0"),
        pl.col("day1").alias("s_day1"))
    return px.join(spy, on="date").select(
        "symbol", "date",
        (pl.col("gap") - pl.col("s_gap")).alias("gap_xs"),
        (pl.col("day0") - pl.col("s_day0")).alias("day0_xs"),
        (pl.col("day1") - pl.col("s_day1")).alias("day1_xs"))


def spearman(a: list[float], b: list[float]) -> float | None:
    if len(a) < 5:
        return None
    df = pl.DataFrame({"a": a, "b": b})
    v = df.select(pl.corr("a", "b", method="spearman")).item()
    return None if v is None else float(v)


def ic_ci(a: list[float], b: list[float], reps: int, rng: random.Random) -> str:
    """Each cell draws from its own copy of the seeded generator, so a cell's interval does
    not change when other rows are added to the report."""
    rng = random.Random(rng.getstate()[1][0])
    ic = spearman(a, b)
    if ic is None:
        return "n/a"
    if len(a) < 15:  # a bootstrap on a handful of events is meaningless
        return f"{ic:+.2f} (too few for an interval)"
    n, stats = len(a), []
    for _ in range(reps):
        idx = [rng.randrange(n) for _ in range(n)]
        v = spearman([a[i] for i in idx], [b[i] for i in idx])
        if v is not None:
            stats.append(v)
    stats.sort()
    lo, hi = stats[int(0.025 * len(stats))], stats[int(0.975 * len(stats)) - 1]
    star = " *" if lo > 0 or hi < 0 else ""
    return f"{ic:+.2f} [{lo:+.2f}, {hi:+.2f}]{star}"


def load_trails(reports: Path) -> dict[tuple[str, int], pl.DataFrame]:
    out = {}
    for f in sorted(reports.glob("agentic_arm*_unmasked_runs.jsonl")):
        m = TRAIL.fullmatch(f.name)
        if not m:
            continue
        tag, year = m.group("tag") or "claude-sonnet-4-6", int(m.group("year"))
        rows = []
        for line in f.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r.get("variant") == "unmasked" and r.get("output"):
                rows.append({"accession": r["accession"], "score": float(r["output"]["score"])})
        if rows:
            out[(tag, year)] = pl.DataFrame(rows).unique("accession", keep="first")
    return out


def tool_use_lines(reports: Path) -> list[str]:
    """Tool calls and point-in-time refusals per model and year, from the saved trails. A
    refusal is a request reaching past the decision time; the guard is in code, so nothing
    is returned. Counted as a leak attempt whatever the intent (proposal: H9 leak-attempt rate)."""
    lines = ["## Tool use and refused requests", "",
             "Every model was offered the same tools behind the same point-in-time guard. "
             "'Refused' = the request reached past the decision time and the guard returned "
             "nothing; it counts as a leak attempt whatever the intent.", "",
             "| Model | Year | Events | Tool calls per event | Not found | Refused (future) "
             "| Events with a refusal |", "|---|---|---|---|---|---|---|"]
    detail = []
    for f in sorted(reports.glob("agentic_arm*_unmasked_runs.jsonl")):
        m = TRAIL.fullmatch(f.name)
        if not m:
            continue
        tag, year = m.group("tag") or "claude-sonnet-4-6", int(m.group("year"))
        rows = [r for r in map(json.loads, f.read_text(encoding="utf-8").splitlines())
                if r.get("variant") == "unmasked"]
        if not rows:
            continue
        calls = [t for r in rows for t in r["tool_calls"]]
        refused = [(r, t) for r in rows for t in r["tool_calls"]
                   if t["status"] == "refused_point_in_time"]
        lines.append(f"| {tag} | {year} | {len(rows)} | {len(calls) / len(rows):.2f} | "
                     f"{sum(t['status'] == 'not_found' for t in calls)} | {len(refused)} | "
                     f"{len({r['accession'] for r, _ in refused})} |")
        detail += [f"| {tag} | {r['symbol']} | {r['decision_ts'][:10]} | {t['tool']} | "
                   f"{t['detail']} |" for r, t in refused]
    lines.append("")
    if detail:
        lines += ["Each refused request:", "", "| Model | Symbol | Decision date | Tool | Guard "
                  "message |", "|---|---|---|---|---|", *detail, ""]
    return lines


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    args = p.parse_args()
    cfg = load_config(args.config)
    reps = cfg.trade_opt.bootstrap_reps
    rng = random.Random(cfg.trade_opt.bootstrap_seed)
    events = load_events(cfg).filter(~pl.col("holdout") & pl.col("exclude_reason").is_null())
    prices = read_dataset(cfg.paths.data_dir, "prices")
    assert prices is not None
    win = windows(prices, cfg.universe.benchmark, cfg.holdout_year)
    ev = events.with_columns(pl.col("decision_ts").dt.date().alias("date")).join(
        win, on=["symbol", "date"], how="left")
    trails = load_trails(cfg.paths.reports_dir)
    tags = sorted({t for t, _ in trails}, key=lambda t: (t != "claude-sonnet-4-6", t))
    years = sorted({y for _, y in trails})

    lines = ["# Models side by side: IC by year and window", "",
             "Same events, prompt, tools and temperature 0 for every model. IC = Spearman "
             "correlation of the score with the move minus SPY; brackets: 95% bootstrap "
             f"interval ({reps} resamples); * = excludes 0. Gap is not tradable; day 0 and day 1 "
             "are. A model whose gap IC falls after its own training cutoff is showing memory.",
             ""]
    for w, label in WINDOWS:
        lines += [f"## {label}", "", "| Model | Cutoff | " + " | ".join(str(y) for y in years)
                  + " |", "|---|---|" + "---|" * len(years)]
        for tag in tags:
            cells = []
            for y in years:
                df = trails.get((tag, y))
                if df is None:
                    cells.append("not run")
                    continue
                j = ev.join(df, on="accession").drop_nulls([w, "score"])
                cells.append(f"{ic_ci(j['score'].to_list(), j[w].to_list(), reps, rng)} "
                             f"(n {j.height})")
            lines.append(f"| {tag} | {CUTOFF_NOTE.get(tag, '')} | " + " | ".join(cells) + " |")
        lines.append("")

    # H5: do the models make the same mistakes? Error = sign miss on the gap, per event.
    lines += ["## Do the models agree? (H5)", "",
              "Pairwise over shared events: rank correlation of scores, and correlation of "
              "errors (score minus a rank-matched gap, per year). High error correlation "
              "before the cutoff that falls after it would point to shared memorized text.", "",
              "| Pair | Year | Events | Score rank corr | Same direction | Error corr |",
              "|---|---|---|---|---|---|"]
    for i, a in enumerate(tags):
        for b in tags[i + 1:]:
            for y in years:
                da, db = trails.get((a, y)), trails.get((b, y))
                if da is None or db is None:
                    continue
                j = (ev.join(da, on="accession").join(db, on="accession", suffix="_b")
                     .drop_nulls(["gap_xs", "score", "score_b"]))
                if j.height < 5:
                    continue
                gr = j["gap_xs"].rank() / j.height
                ea = (j["score"].rank() / j.height - gr).to_list()
                eb = (j["score_b"].rank() / j.height - gr).to_list()
                same = ((j["score"].sign() == j["score_b"].sign()).mean())
                sc = spearman(j["score"].to_list(), j["score_b"].to_list())
                ec = spearman(ea, eb)
                lines.append(f"| {a} vs {b} | {y} | {j.height} | "
                             f"{'n/a' if sc is None else f'{sc:+.2f}'} | {same:.0%} | "
                             f"{'n/a' if ec is None else f'{ec:+.2f}'} |")
    lines += ["", *tool_use_lines(cfg.paths.reports_dir)]
    out = cfg.paths.reports_dir / "cross_model_ic.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
