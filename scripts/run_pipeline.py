"""Run the pipeline through a state, resuming from the last one finished.

    uv run --env-file .env python scripts/run_pipeline.py --until SIZED

Scores the smoke set unless --full-universe is passed. CLAUDE.md requires a pilot cost and
throughput report, and approval, before a full-universe run.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from tc.config import startup
from tc.control.orchestrator import run_pipeline
from tc.control.state import RunState, RunStateStore
from tc.control.steps import StepPaths, build_backend, make_steps


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--until", type=RunState, default=RunState.SIZED)
    p.add_argument("--full-universe", action="store_true", help="Requires explicit approval.")
    args = p.parse_args()

    cfg, _ = startup(args.config)
    reports = cfg.paths.reports_dir
    backend = build_backend(cfg.analyst, cfg)
    paths = StepPaths(
        mask_meta=Path("config/mask_meta.yaml"), cutoffs=Path("config/cutoffs.yaml"),
        thresholds=reports / "auditor_thresholds.json",
    )
    limit = None if args.full_universe else cfg.analyst.smoke_events
    steps = make_steps(cfg, backend, paths, limit=limit)
    ran = run_pipeline(RunStateStore(reports / "run_state.json"), steps, until=args.until)
    print("ran:", ", ".join(ran) or "nothing; already at or past that state")
    print(f"LLM calls: {backend.calls}, cache hits: {backend.cache_hits}")


if __name__ == "__main__":
    main()
