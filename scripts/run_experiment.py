"""Run an experiment: every variant through the LangGraph graphs, one comparison table.

    uv run python scripts/run_experiment.py experiments/<name>.yaml

See tc.experiments.runner and docs/experiments.md. Overrides apply only inside that run and
never change config/decisions.yaml; integrity rules and keys are refused.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import polars as pl

from tc.experiments.runner import RUNS, run


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("experiment", type=Path)
    p.add_argument("--runs", type=Path, default=RUNS)
    p.add_argument("--run-id")
    a = p.parse_args()
    table = run(a.experiment, a.runs, a.run_id)
    with pl.Config(tbl_rows=200, tbl_cols=20, tbl_width_chars=200):
        print(table)


if __name__ == "__main__":
    main()
