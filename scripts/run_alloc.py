"""Held books F (multi-factor equity) and M (multi-asset risk parity), versions A and B.

    uv run python scripts/run_alloc.py freeze --book F
    uv run python scripts/run_alloc.py run --book F --period calibration|test|final

Rules: docs/portfolio_prereg.md sections 8-10; config/alloc.yaml. Output under
reports/portfolio/{books,runs,trades} (the dashboard reads books/) and gate_<B>.json.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from tc.portfolio.legacy.alloc import AllocCtx, freeze, load_alloc_cfg, run

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("cmd", choices=["freeze", "run"])
    p.add_argument("--book", choices=["F", "M"], required=True)
    p.add_argument("--period", choices=["calibration", "test", "final"])
    p.add_argument("--config", type=Path, default=ROOT / "config" / "alloc.yaml")
    a = p.parse_args()
    ctx = AllocCtx(root=ROOT, cfg=load_alloc_cfg(a.config))
    if a.cmd == "freeze":
        print(f"frozen: {freeze(ctx, a.book)}")
        return
    if not a.period:
        p.error("--period is required")
    print(json.dumps(run(ctx, a.book, a.period), indent=1, default=str))


if __name__ == "__main__":
    main()
