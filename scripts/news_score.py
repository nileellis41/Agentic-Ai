"""Score news-arm symbol-days with the pinned LLM (stage 1). Cost cap is required.

    uv run --env-file ../.env --env-file .env python scripts/news_score.py \
        --pilot 300 --cost-cap 0.50
    uv run --env-file ../.env --env-file .env python scripts/news_score.py \
        --years 2016 2017 --cost-cap 5

--pilot draws a seeded sample of symbol-days spread over every panel year; --years scores
every non-earnings symbol-day with news in those years. Records append to
reports/news_arm/scores_<tag>.jsonl; finished keys are skipped, and the LLM cache makes any
re-run free. The holdout year cannot be requested (the panel holds no such rows).
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

import polars as pl

from tc.config import load_config, require_env
from tc.control.gates import CostMeter, SchemaBreaker
from tc.control.steps import build_backend
from tc.news.config import load_news_config
from tc.news.score import score_day, select_stories


def todo_days(panel: pl.DataFrame, years: list[int] | None, pilot: int | None,
              seed: int) -> pl.DataFrame:
    days = panel.filter((pl.col("n_stories") > 0) & ~pl.col("earnings_window")).select(
        "symbol", "date", year=pl.col("date").dt.year())
    if years:
        return days.filter(pl.col("year").is_in(years)).sort("date", "symbol")
    assert pilot is not None
    per_year = max(1, pilot // days["year"].n_unique())
    return (days.with_columns(r=pl.int_range(pl.len()).shuffle(seed).over("year"))
            .filter(pl.col("r") < per_year).drop("r").sort("date", "symbol"))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/news_arm.yaml"))
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--pilot", type=int)
    g.add_argument("--years", type=int, nargs="+")
    p.add_argument("--cost-cap", type=float, required=True)
    p.add_argument("--threads", type=int, default=8)
    p.add_argument("--model-config", type=Path, help="Override llm.model_config (pilots).")
    p.add_argument("--variant", choices=["primary", "sensitivity"], default="primary",
                   help="sensitivity = panel with fiscal.ai; output tag gets _sens.")
    p.add_argument("--tag", default=None, help="Output tag; defaults to the model config stem.")
    args = p.parse_args()

    ncfg, cfg = load_news_config(args.config)
    model_path = args.model_config or ncfg.llm.model_config_path
    mcfg = load_config(model_path)
    if args.cost_cap > ncfg.llm.cost_cap_usd:
        raise SystemExit(f"--cost-cap above the config cap ${ncfg.llm.cost_cap_usd}")
    require_env("EDGAR_USER_AGENT")
    backend = build_backend(mcfg.agentic_analyst, cfg)
    c = mcfg.control
    meter = CostMeter(args.cost_cap, c.input_usd_per_mtok, c.output_usd_per_mtok,
                      c.cache_write_multiplier, c.cache_read_multiplier)
    breaker = SchemaBreaker(c.schema_failure_threshold, c.schema_failure_min_events)

    d = cfg.paths.data_dir / "parquet" / (
        "news_panel" if args.variant == "primary" else "news_panel_sensitivity")
    panel, assigned = pl.read_parquet(d / "panel.parquet"), pl.read_parquet(d / "assigned.parquet")
    tag = (args.tag or model_path.stem) + ("_sens" if args.variant == "sensitivity" else "")
    out = cfg.paths.reports_dir / "news_arm" / f"scores_{tag}.jsonl"
    done: set[tuple[str, str]] = set()
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done.add((r["symbol"], r["date"]))
    todo = [(s, day) for s, day, _ in todo_days(panel, args.years, args.pilot,
                                                cfg.checks.seed).iter_rows()
            if (s, day.isoformat()) not in done]
    print(f"{len(todo)} symbol-days to score ({len(done)} already in {out.name})", flush=True)

    counts = assigned.group_by("symbol", "date").agg(n=pl.len())
    n_total = {(s, day): n for s, day, n in counts.iter_rows()}
    lock = threading.Lock()
    t0, n_ok, n_fail = time.time(), 0, 0
    seen = [0, 0]

    def work(symbol: str, day: date) -> dict:
        rows = select_stories(assigned, symbol, day, ncfg.llm.max_headlines_per_call)
        return score_day(backend, symbol, day, rows, n_total[(symbol, day)], ncfg.llm)

    out.parent.mkdir(parents=True, exist_ok=True)
    stopped = None
    with out.open("a", encoding="utf-8") as f, ThreadPoolExecutor(args.threads) as pool:
        futures = [pool.submit(work, s, day) for s, day in todo]
        try:
            for i, fut in enumerate(as_completed(futures), 1):
                rec = fut.result()
                with lock:  # charge fresh tokens only: cache replays cost nothing
                    fin, fout = backend.fresh_input_tokens, backend.fresh_output_tokens
                    meter.add(fin - seen[0], fout - seen[1])
                    seen[:] = [fin, fout]
                    breaker.record(rec["ok"])
                    n_ok += rec["ok"]
                    n_fail += not rec["ok"]
                    f.write(json.dumps(rec, default=str) + "\n")
                    if i % 100 == 0:
                        f.flush()
                        print(f"  {i}/{len(todo)} ok {n_ok} fail {n_fail} "
                              f"${meter.spent_usd:.3f} {i / (time.time() - t0):.1f}/s",
                              flush=True)
        except Exception as exc:  # stop cleanly on the cap, the breaker or an API error
            stopped = f"{type(exc).__name__}: {exc}"
            for fut in futures:
                fut.cancel()
    secs = time.time() - t0
    print(f"done: ok {n_ok}, failed {n_fail}, fresh calls {backend.calls}, cache hits "
          f"{backend.cache_hits}, fresh tokens in/out {backend.fresh_input_tokens:,}/"
          f"{backend.fresh_output_tokens:,}, cost ${meter.spent_usd:.4f}, {secs:.0f}s"
          + (f"\nSTOPPED: {stopped}" if stopped else ""))


if __name__ == "__main__":
    main()
