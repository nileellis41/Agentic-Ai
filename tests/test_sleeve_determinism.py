"""sleeve_returns is identical across processes (Nile 2026-12-08, decision 3): turnover is summed
in a fixed (sorted) order, not in the order of a set of names, which follows the hash seed."""

from __future__ import annotations

import os
import subprocess
import sys

SCRIPT = r"""
import random
from datetime import date
import polars as pl
from tc.agents.sleeves import sleeve_returns
rng = random.Random(0)
names = [f"I{i:02d}" for i in range(40)]
rows, dec = [], []
for m in range(1, 13):
    d = date(2019, m, 28)
    for n in names:
        rows.append({"date": d, "instrument": n, "vol_12m": rng.uniform(0.05, 0.3),
                     "ret_next": rng.gauss(0, 0.02)})
        dec.append({"date": d, "instrument": n, "net": rng.gauss(0, 1),
                    "position": rng.choice([-1.0, 0.0, 1.0])})
r = sleeve_returns(pl.DataFrame(rows), pl.DataFrame(dec), "us_rates")
print(repr(r["turnover"].to_list()), repr(r["ret"].to_list()))
"""


def _run(seed: str) -> str:
    env = {**os.environ, "PYTHONHASHSEED": seed}
    return subprocess.run([sys.executable, "-c", SCRIPT], env=env, capture_output=True,
                          text=True, check=True).stdout


def test_turnover_and_returns_identical_across_hash_seeds() -> None:
    outs = {_run(s) for s in ("1", "2", "3", "4")}
    assert len(outs) == 1
