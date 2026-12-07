"""Run a quant book of docs/portfolio_prereg.md: freeze, fit, then score one window.

    uv run python scripts/run_book.py freeze --book O
    uv run python scripts/run_book.py fit    --book O
    uv run python scripts/run_book.py run    --book O --period fit
    uv run python scripts/run_book.py run    --book O --period final  # only if gate passed
    uv run python scripts/run_book.py run    --book E --period test --variant ungated
    uv run python scripts/run_book.py run    --book E --period test --rules-off pm_limits
    uv run python scripts/run_book.py status

Input: data/parquet/portfolio/panel_<B>.parquet (contract in config/portfolio.yaml).
Output: reports/portfolio/{books,traces,trades,runs}/<run>.parquet|json, read by the dashboard.
No LLM anywhere. Every refusal (not frozen, frozen inputs changed, 2025, gate not passed) is
deliberate: see tc.portfolio.engine.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from tc.portfolio.engine import (
    Ctx,
    fit,
    fit_path,
    freeze,
    frozen_path,
    gate_path,
    load_portfolio_cfg,
    run,
)

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("cmd", choices=["freeze", "fit", "run", "status"])
    p.add_argument("--book", choices=["E", "O", "H"])
    p.add_argument("--period", choices=["fit", "test", "final"])
    p.add_argument("--variant", default="primary", choices=["primary", "ungated"])
    p.add_argument("--rules-off", nargs="*", default=[])
    p.add_argument("--config", type=Path, default=ROOT / "config" / "portfolio.yaml")
    a = p.parse_args()
    ctx = Ctx(root=ROOT, cfg=load_portfolio_cfg(a.config), cfg_path=a.config)
    if a.cmd == "status":
        for bid in ctx.cfg.books:
            panel = (ctx.panels / f"panel_{bid}.parquet").exists()
            gate = (
                json.loads(gate_path(ctx, bid).read_text())
                if gate_path(ctx, bid).exists()
                else None
            )
            print(
                f"{bid}: panel={'yes' if panel else 'MISSING'} "
                f"frozen={frozen_path(ctx, bid).exists()} "
                f"fit={fit_path(ctx, bid).exists()} gate={gate}"
            )
        return
    if not a.book:
        p.error("--book is required")
    if a.cmd == "freeze":
        print(f"frozen: {freeze(ctx, a.book)}")
    elif a.cmd == "fit":
        f = fit(ctx, a.book)
        print(
            f"fit {a.book}: band {f.band:.4f}, vix {f.vix_threshold}, ratio {f.ratio_threshold}, "
            f"{f.n_fit} fit rows ({f.n_band} for the band)"
        )
    else:
        if not a.period:
            p.error("--period is required for run")
        s = run(ctx, a.book, a.period, variant=a.variant, rules_off=tuple(a.rules_off))
        print(json.dumps({k: s[k] for k in s if k not in ("run_id",)}, indent=1, default=str))


if __name__ == "__main__":
    main()
