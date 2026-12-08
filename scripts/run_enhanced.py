"""Stock-picking v2, enhanced index (prereg section 11): freeze, then score periods in order.

    uv run python scripts/run_enhanced.py freeze
    uv run python scripts/run_enhanced.py run --periods calibration test final

Signals are built once per process and shared by the periods asked for.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from tc.portfolio.legacy.enhanced import Ctx, build_signals, freeze, load_data, load_enhanced_cfg, run

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("cmd", choices=["freeze", "run"])
    p.add_argument("--periods", nargs="+", choices=["calibration", "test", "final"])
    p.add_argument("--config", type=Path, default=ROOT / "config" / "enhanced.yaml")
    a = p.parse_args()
    ctx = Ctx(root=ROOT, cfg=load_enhanced_cfg(a.config))
    if a.cmd == "freeze":
        print(f"frozen: {freeze(ctx)}")
        return
    data = load_data(ctx)
    sigs = build_signals(ctx, data)
    for period in a.periods or []:
        s = run(ctx, period, data=data, sigs=sigs)
        print(json.dumps({k: s[k] for k in ("run", "beats_spy")}, default=str))


if __name__ == "__main__":
    main()
