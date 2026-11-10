"""Phase 2: run the five data checks and write reports/data_checks.md.

    uv run --env-file .env python scripts/run_checks.py
"""

from __future__ import annotations

import argparse
from pathlib import Path

from tc.checks.data_checks import run_checks, write_report
from tc.config import startup


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    args = p.parse_args()

    cfg, _ = startup(args.config)
    results = run_checks(cfg)
    path = write_report(cfg, results)
    for r in results:
        print(f"{r.number}. {r.status:4} {r.title}: {r.summary}")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
