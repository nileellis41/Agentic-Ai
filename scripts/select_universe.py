"""Draw the study universe from a membership file. Writes a CSV; config is edited by hand.

    uv run python scripts/select_universe.py --members members.csv --total 100 --seed 20261028

members.csv columns: symbol, sector, market_cap, all as of the membership date.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import polars as pl

from tc.universe.select import select_universe


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--members", type=Path, required=True)
    p.add_argument("--total", type=int, required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--out", type=Path, default=Path("reports/universe_selection.csv"))
    args = p.parse_args()

    drawn = select_universe(pl.read_csv(args.members), args.total, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    drawn.write_csv(args.out)
    print(f"wrote {args.out}: {drawn['selected'].sum()} selected of {drawn.height}")


if __name__ == "__main__":
    main()
