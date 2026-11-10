"""Phase 7: backtest an arm on non-holdout events and write reports/backtest_<arm>.md.

    uv run --env-file .env python scripts/run_backtest.py --arm baseline
    uv run --env-file .env python scripts/run_backtest.py --arm analyst

There is no unseal flag: 2025 is scored once after the freeze, by a separate decision.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from tc.backtest.run import run_arm
from tc.config import startup


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--arm", choices=("baseline", "analyst"), required=True)
    args = p.parse_args()

    cfg, _ = startup(args.config)
    print(f"wrote {run_arm(args.arm, cfg, Path('config/cutoffs.yaml'))}")


if __name__ == "__main__":
    main()
