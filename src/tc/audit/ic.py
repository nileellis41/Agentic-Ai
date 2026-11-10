"""Spearman IC with a bootstrap confidence interval, for reports."""

from __future__ import annotations

import random

import polars as pl


def ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=values.__getitem__)
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2
        i = j + 1
    return out


def pearson(x: list[float], y: list[float]) -> float | None:
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y, strict=True))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    return None if sxx == 0 or syy == 0 else sxy / (sxx * syy) ** 0.5


def ic_ci(df: pl.DataFrame, col: str, ret: str, resamples: int,
          seed: int) -> tuple[int, float | None, float | None, float | None]:
    """(n, Spearman IC, 2.5th and 97.5th percentile of a bootstrap over events). Ranks are
    taken once on the full sample and resampled with the rows."""
    rows = df.select(col, ret).drop_nulls()
    n = rows.height
    if n < 10:
        return n, None, None, None
    rx, ry = ranks(rows[col].to_list()), ranks(rows[ret].to_list())
    ic = pearson(rx, ry)
    rng = random.Random(seed)
    draws = []
    for _ in range(resamples):
        idx = [rng.randrange(n) for _ in range(n)]
        v = pearson([rx[i] for i in idx], [ry[i] for i in idx])
        if v is not None:
            draws.append(v)
    draws.sort()
    return n, ic, draws[int(0.025 * len(draws))], draws[int(0.975 * len(draws)) - 1]


