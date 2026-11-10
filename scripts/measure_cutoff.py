"""Measure a model's effective cutoff with a monthly recall ladder. Prints it; writes on --write.

    uv run --env-file .env python scripts/measure_cutoff.py --since 2022-01-01

Sealed holdout rows have no returns, so the ladder cannot see months inside the holdout year.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import polars as pl
import yaml

from tc.agents.auditor import RecallAnswer, recall_flag, recall_messages
from tc.audit.stats import measured_cutoff, recall_ladder
from tc.checks.data_checks import md_table
from tc.config import require_set, startup
from tc.control.pipeline import load_events
from tc.control.steps import _companies, build_backend
from tc.llm.validate import call_validated


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--since", type=date.fromisoformat, required=True)
    p.add_argument("--cutoffs", type=Path, default=Path("config/cutoffs.yaml"))
    p.add_argument("--write", action="store_true", help="Record the result in the cutoffs file.")
    args = p.parse_args()

    cfg, _ = startup(args.config)
    margin = float(require_set(cfg.auditor.cutoff_margin, "auditor.cutoff_margin"))
    min_answered = int(require_set(cfg.auditor.cutoff_min_answered, "auditor.cutoff_min_answered"))
    backend = build_backend(cfg.analyst, cfg)
    companies = _companies(cfg)
    events = load_events(cfg).filter(
        (pl.col("decision_ts").dt.date() >= args.since)
        & pl.col("ret_reaction").is_not_null()
    )
    rows = []
    for e in events.to_dicts():
        call = call_validated(
            backend,
            recall_messages(companies[e["symbol"]], e["fiscal_period"], e["fiscal_year"]),
            RecallAnswer,
        )
        if call.output is None:
            continue
        answer = call.output.answer
        rows.append({"decision_ts": e["decision_ts"], "recall": answer,
                     "recall_correct": recall_flag(answer, e["ret_reaction"])})
    ladder = recall_ladder(pl.DataFrame(rows))
    print(md_table(ladder))
    cutoff = measured_cutoff(ladder, cfg.auditor.recall_chance, margin, min_answered)
    print(f"measured cutoff for {backend.model}: {cutoff}")
    if args.write:
        if cutoff is None:
            raise SystemExit("no month cleared the bar; nothing written")
        existing = yaml.safe_load(args.cutoffs.read_text("utf-8")) if args.cutoffs.exists() else {}
        args.cutoffs.write_text(
            yaml.safe_dump({**(existing or {}), backend.model: cutoff}), encoding="utf-8"
        )
        print(f"wrote {args.cutoffs}")


if __name__ == "__main__":
    main()
