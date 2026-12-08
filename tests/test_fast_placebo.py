"""Vectorized placebo (tc.experiments.fast_placebo): exactly the graph's result."""

from __future__ import annotations

import random

import numpy as np
import pytest

from tc.experiments.books import DATA


def test_py_sum_matches_python_sum_bit_for_bit() -> None:
    from tc.experiments.fast_placebo import py_sum
    rng = random.Random(3)
    for n in (1, 2, 3, 5, 9):
        rows = [[rng.choice([0.0, rng.uniform(0, 3), rng.uniform(0, 1e-9), 1e16])
                 for _ in range(n)] for _ in range(2000)]
        got = py_sum([np.array([r[i] for r in rows]) for i in range(n)])
        assert all(float(g) == sum(r) for g, r in zip(got, rows, strict=True))


@pytest.mark.parametrize("sleeve", ["us_rates", "hy"])
def test_real_evidence_through_vectorized_path_equals_the_graph(sleeve: str) -> None:
    if not (DATA / sleeve / "panel.parquet").is_file():
        pytest.skip(f"no {sleeve} panel on this machine")
    from tc.agents.sleeves import windows
    from tc.experiments import fast_placebo as fp
    from tc.experiments.books import get_book
    panel = fp.hy_panel() if sleeve == "hy" else get_book(sleeve).panel()
    wins = {w: v for w, v in windows(sleeve).items() if w != "fit"}
    res = fp.exact_check(panel, sleeve, wins, get_book(sleeve).periods_per_year)
    assert res["exact"], res["detail"]
