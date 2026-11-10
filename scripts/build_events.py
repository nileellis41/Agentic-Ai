"""Phase 3: build the event table. Refuses to run until reports/data_checks.md is confirmed.

    uv run --env-file .env python scripts/build_events.py
"""

from __future__ import annotations

import argparse
from pathlib import Path

from tc.config import startup
from tc.control.gates import require_phase2_confirmed
from tc.events.build import build_events, write_events


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--unseal-holdout", action="store_true", help="Requires explicit approval.")
    args = p.parse_args()

    cfg, _ = startup(args.config)
    require_phase2_confirmed(cfg.paths.reports_dir / "data_checks.md")
    df, stats = build_events(cfg, unseal_holdout=args.unseal_holdout)
    path = write_events(df, cfg.paths.data_dir)
    print(f"wrote {path}: {df.height} events")
    for reason, n in sorted(stats.counts.items()):
        print(f"  {reason}: {n}")


if __name__ == "__main__":
    main()
