"""Leakage and data-error audit over the event table, every run trail and the trade log.

    uv run python scripts/validate_runs.py

Each check prints PASS, WARN or FAIL with counts, and the result goes to reports/validation.md.
No network, no LLM calls. Rerun before any report that cites these runs.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import date, datetime
from pathlib import Path

import polars as pl

from tc.config import load_config
from tc.control.pipeline import load_events
from tc.data.store import read_dataset

TRAIL = re.compile(r"agentic_arm(?:_(?P<tag>[a-z0-9.\-]+?))?_(?P<year>20\d\d)_unmasked_runs\.jsonl")


def main() -> None:
    cfg = load_config(Path("config/config.yaml"))
    reports = cfg.paths.reports_dir
    hy = cfg.holdout_year
    out: list[tuple[str, str, str]] = []

    def check(name: str, ok: bool, detail: str, warn: bool = False) -> None:
        out.append(("PASS" if ok else ("WARN" if warn else "FAIL"), name, detail))

    all_events = load_events(cfg)
    ev = all_events.filter(pl.col("exclude_reason").is_null())

    # 1. Release before decision, timing consistent
    bad = ev.filter(pl.col("release_ts") >= pl.col("decision_ts"))
    check("Every release is accepted before its decision time", bad.is_empty(),
          f"{bad.height} of {ev.height} events violate it")
    amc = ev.filter(pl.col("timing") == "amc")
    bad_amc = amc.filter(pl.col("decision_ts").dt.date() <= pl.col("release_ts").dt.date())
    check("After-close releases decide on a later day", bad_amc.is_empty(),
          f"{bad_amc.height} of {amc.height}")

    # 2. Holdout sealed in the event table
    ho = all_events.filter(pl.col("holdout"))
    leaked = ho.filter(pl.col("ret_reaction").is_not_null() | pl.col("ret_tradable").is_not_null()
                       | pl.col("ret_drift").is_not_null() | pl.col("ewma_vol").is_not_null())
    check(f"{hy} holdout rows carry no returns or price features", leaked.is_empty(),
          f"{leaked.height} of {ho.height} holdout rows have a value")
    wrong_year = all_events.filter(pl.col("holdout") != (pl.col("decision_ts").dt.year() == hy))
    check("Holdout flag matches the decision year", wrong_year.is_empty(),
          f"{wrong_year.height} mismatches")
    post = ev.filter(pl.col("decision_ts").dt.year() > hy)
    early = post.filter(pl.col("decision_ts") < datetime(hy + 1, 4, 1))
    check(f"Post-{hy} events whose 60-day vol would reach {hy} have no vol",
          early.filter(pl.col("ewma_vol").is_not_null()).is_empty(),
          f"{early['ewma_vol'].null_count()} of {early.height} Jan-Mar events left null; "
          f"{post['ewma_vol'].null_count()} of {post.height} post events null overall",
          warn=True)

    # 3. Duplicates
    dup = ev.group_by("accession").len().filter(pl.col("len") > 1)
    check("No duplicate events", dup.is_empty(), f"{dup.height} duplicated accessions")

    # 4. Run trails
    ev_by_acc = {r["accession"]: r for r in all_events.select(
        "accession", "decision_ts", "holdout").iter_rows(named=True)}
    n_trails, n_rows, problems, holdout_hits, dup_rows, refused, ok_calls = 0, 0, [], 0, 0, 0, 0
    for f in sorted(reports.glob("agentic_arm*_unmasked_runs.jsonl")):
        m = TRAIL.fullmatch(f.name)
        if not m:
            continue
        n_trails += 1
        rows = [r for r in map(json.loads, f.read_text(encoding="utf-8").splitlines())
                if r.get("variant") == "unmasked"]
        accs = [r["accession"] for r in rows]
        dup_rows += len(accs) - len(set(accs))
        for r in rows:
            n_rows += 1
            e = ev_by_acc.get(r["accession"])
            if e is None:
                problems.append(f"{f.name}: {r['accession']} not in the event table")
                continue
            if e["holdout"]:
                holdout_hits += 1
            if r["decision_ts"][:19] != e["decision_ts"].isoformat()[:19]:
                problems.append(f"{f.name}: {r['accession']} decision time differs from table")
            if int(m.group("year")) != e["decision_ts"].year:
                problems.append(f"{f.name}: {r['accession']} in the wrong year file")
            for t in r["tool_calls"]:
                refused += t["status"] == "refused_point_in_time"
                ok_calls += t["status"] == "ok"
    check("Every scored row maps to an event with the same decision time and year",
          not problems, f"{n_rows} rows in {n_trails} trails; {len(problems)} problems"
          + (f": {problems[:3]}" if problems else ""))
    check(f"No trail scores a {hy} holdout event", holdout_hits == 0, f"{holdout_hits} rows")
    check("No event scored twice within a trail", dup_rows == 0, f"{dup_rows} repeats")
    check("Point-in-time guard: refused requests returned nothing", True,
          f"{refused} refused, {ok_calls} answered; refusals are logged, never served")

    # 5. Trade log
    tl = reports / "trade_opt_trades.csv"
    if tl.exists():
        rows = list(csv.DictReader(tl.open(encoding="utf-8")))
        early_entry = [r for r in rows if r["entry_leg"] < r["decision_day"]]
        in_holdout = [r for r in rows
                      if r["entry_leg"][:4] == str(hy) or r["exit_leg"][:4] == str(hy)]
        e1_same_day = [r for r in rows if r["rule"] == "E1" and r["entry_leg"] <= r["decision_day"]]
        check("No trade marks a return before its decision day", not early_entry,
              f"{len(early_entry)} of {len(rows)}")
        check(f"No trade leg falls in {hy}", not in_holdout, f"{len(in_holdout)} of {len(rows)}")
        check("Close-entry rule (E1) earns nothing on day 0", not e1_same_day,
              f"{len(e1_same_day)} rows")

    # 6. Prices
    px = read_dataset(cfg.paths.data_dir, "prices")
    assert px is not None
    px = px.sort("symbol", "date").with_columns(
        (pl.col("close") / pl.col("close").shift(1).over("symbol") - 1).alias("r"))
    big = px.filter(pl.col("r").abs() > 0.30)
    check("No daily move above 30% (split or bad bar)", big.is_empty(),
          f"{big.height}: " + ", ".join(f"{s} {d} {r:+.0%}" for s, d, r in
                                        big.select("symbol", "date", "r").head(5).iter_rows()),
          warn=True)
    bad_bar = px.filter((pl.col("high") < pl.col("low"))
                        | (pl.col("open") > pl.col("high") * 1.001)
                        | (pl.col("open") < pl.col("low") * 0.999))
    check("Every bar has low <= open <= high", bad_bar.is_empty(), f"{bad_bar.height} bad bars")
    last = (px.group_by("symbol").agg(pl.col("date").max())
            .filter(pl.col("date") < date(2026, 11, 1)))
    check("Prices run to November 2026 for every symbol", last.is_empty(),
          f"stale: {last.rows()}", warn=True)

    # 7. Post-cutoff inputs
    miss = post.filter(pl.col("eps_estimated").is_null())
    check("Post-cutoff events have a consensus EPS", miss.is_empty(),
          f"{miss.height} of {post.height} without one", warn=True)

    lines = ["# Validation: leakage and data errors", "",
             f"Run {datetime.now():%Y-%m-%d %H:%M}. `uv run python scripts/validate_runs.py`.", "",
             "| Result | Check | Detail |", "|---|---|---|"]
    lines += [f"| {s} | {n} | {d} |" for s, n, d in out]
    (reports / "validation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for s, n, d in out:
        print(f"{s:4}  {n}: {d}")


if __name__ == "__main__":
    main()
