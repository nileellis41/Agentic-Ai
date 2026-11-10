"""Sample-level tests: difference-in-differences, coverage response, recall ladder, bootstrap."""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass

import polars as pl


def information_coefficient(df: pl.DataFrame, score: str, ret: str) -> float | None:
    """Spearman rank correlation. None when fewer than 3 complete rows or no variation."""
    rows = df.select(score, ret).drop_nulls()
    if rows.height < 3 or rows[score].n_unique() < 2 or rows[ret].n_unique() < 2:
        return None
    return rows.select(pl.corr(score, ret, method="spearman")).item()


def hit_rate(df: pl.DataFrame, score: str, ret: str) -> float | None:
    rows = df.select(score, ret).drop_nulls().filter((pl.col(score) != 0) & (pl.col(ret) != 0))
    if rows.is_empty():
        return None
    return rows.select((pl.col(score).sign() == pl.col(ret).sign()).mean()).item()


Metric = Callable[[pl.DataFrame, str, str], float | None]


def premium(
    df: pl.DataFrame, metric: Metric = information_coefficient, ret: str = "ret_reaction"
) -> float | None:
    """(U - M) pre minus (U - M) post, on the `score` and `masked_score` columns."""
    gaps = []
    for period in ("pre", "post"):
        part = df.filter(pl.col("period") == period)
        u, m = metric(part, "score", ret), metric(part, "masked_score", ret)
        if u is None or m is None:
            return None
        gaps.append(u - m)
    return gaps[0] - gaps[1]


@dataclass(frozen=True)
class DoseResponse:
    table: pl.DataFrame  # one row per (period, tercile) with its premium gap
    triple_difference: float | None
    n_missing_coverage: int


def coverage_dose_response(
    df: pl.DataFrame, metric: Metric = information_coefficient, ret: str = "ret_reaction"
) -> DoseResponse:
    """H8: (U - M) by coverage tercile, pre vs. post. Analysis only: never a feature (rule 8)."""
    missing = df["coverage_30d"].null_count()
    usable = df.filter(pl.col("coverage_30d").is_not_null())
    if usable.is_empty():
        raise ValueError("no coverage_30d values; H8 is not testable until a source is chosen")
    tagged = usable.with_columns(
        (pl.col("coverage_30d").rank("ordinal") * 3 / (usable.height + 1)).floor().cast(pl.Int64)
        .alias("tercile")
    )
    rows = []
    for (period, tercile), part in tagged.group_by(["period", "tercile"]):
        u, m = metric(part, "score", ret), metric(part, "masked_score", ret)
        gap = None if u is None or m is None else u - m
        rows.append({"period": period, "tercile": tercile, "n": part.height, "gap": gap})
    table = pl.DataFrame(rows, schema={"period": pl.String, "tercile": pl.Int64, "n": pl.Int64,
                                       "gap": pl.Float64}).sort("period", "tercile")

    def spread(period: str) -> float | None:
        part = table.filter(pl.col("period") == period).sort("tercile")
        gaps = part["gap"].to_list()
        return None if len(gaps) < 3 or None in (gaps[0], gaps[-1]) else gaps[-1] - gaps[0]

    pre, post = spread("pre"), spread("post")
    triple = None if pre is None or post is None else pre - post
    return DoseResponse(table, triple, missing)


def recall_ladder(df: pl.DataFrame) -> pl.DataFrame:
    """Monthly recall accuracy on up/down answers, with the unknown rate reported beside it."""
    return (
        df.with_columns(pl.col("decision_ts").dt.truncate("1mo").dt.date().alias("month"))
        .group_by("month")
        .agg(
            pl.len().alias("n"),
            (pl.col("recall") == "unknown").mean().alias("unknown_rate"),
            (pl.col("recall") != "unknown").sum().alias("n_answered"),
            pl.col("recall_correct").filter(pl.col("recall") != "unknown").mean().alias("accuracy"),
        )
        .sort("month")
    )


def measured_cutoff(ladder: pl.DataFrame, chance: float, margin: float, min_answered: int):
    """Last month with accuracy above chance plus margin, on enough answers. None if none."""
    above = ladder.filter(
        (pl.col("n_answered") >= min_answered) & (pl.col("accuracy") > chance + margin)
    )
    return None if above.is_empty() else above["month"].max()


def cluster_bootstrap(
    df: pl.DataFrame,
    stat: Callable[[pl.DataFrame], float | None],
    *,
    cluster: str = "symbol",
    n_resamples: int,
    seed: int,
    alpha: float = 0.05,
) -> tuple[float, float] | None:
    """Percentile interval, resampling whole firms. None when no resample gives a statistic."""
    rng = random.Random(seed)
    parts = df.partition_by(cluster)
    draws = []
    for _ in range(n_resamples):
        value = stat(pl.concat(rng.choices(parts, k=len(parts))))
        if value is not None:
            draws.append(value)
    if not draws:
        return None
    draws.sort()
    return draws[int(alpha / 2 * (len(draws) - 1))], draws[int((1 - alpha / 2) * (len(draws) - 1))]
