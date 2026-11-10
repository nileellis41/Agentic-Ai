"""Day-1 arm: enter at the decision-day close, exit at the next close, excess over SPY.

Rules are direction only (+1 long, -1 short, 0 no trade) with equal size, so they compare
like for like. Nothing is fit: the rules come from the event-window study, where day 1 was
picked on calibration years and confirmed on test years. Costs are charged per round trip.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from math import sqrt
from pathlib import Path

import polars as pl

RET = "day1_xs"


def sign(col: str) -> pl.Expr:
    return pl.col(col).sign()


def agree(a: str, b: str) -> pl.Expr:
    """Follow `a` only when `b` points the same way; otherwise no trade."""
    return pl.when(pl.col(a).sign() == pl.col(b).sign()).then(pl.col(a).sign()).otherwise(0.0)


RULES: dict[str, tuple[str, pl.Expr, tuple[str, ...]]] = {
    # name -> (label, position expression, columns it needs)
    "gap": ("Follow the gap", sign("gap_xs"), ("gap_xs",)),
    "agent": ("Agent score alone", sign("agent"), ("agent",)),
    "gap_agent": ("Gap, only when agent agrees", agree("gap_xs", "agent"), ("gap_xs", "agent")),
    "quant": ("Quant v4 alone", sign("quant_v4"), ("quant_v4",)),
    "gap_quant": ("Gap, only when quant v4 agrees", agree("gap_xs", "quant_v4"),
                  ("gap_xs", "quant_v4")),
}


@dataclass(frozen=True)
class TradeStats:
    events: int
    trades: int
    mean_net: float | None
    t: float | None
    hit: float | None
    total_net: float


def trade_stats(df: pl.DataFrame, rule: str, cost_round_trip: float) -> TradeStats:
    """Events missing an input or the return are skipped; a 0 position is no trade."""
    _, pos, needs = RULES[rule]
    rows = df.drop_nulls([*needs, RET]).with_columns(pos.alias("_pos"))
    trades = rows.filter(pl.col("_pos") != 0).select(
        (pl.col("_pos") * pl.col(RET) - cost_round_trip).alias("net")
    )["net"]
    n = trades.len()
    if n < 2:
        return TradeStats(rows.height, n, None, None, None, float(trades.sum()))
    m, sd = float(trades.mean()), float(trades.std())
    return TradeStats(rows.height, n, m, None if sd == 0 else m / (sd / sqrt(n)),
                      float((trades > 0).mean()), float(trades.sum()))


def agent_scores(
    path: Path, variant: str | None, with_confidence: bool = False
) -> pl.DataFrame:
    """Scores from a saved run trail. `variant` None reads every row (investigator trails).
    `with_confidence` adds the model's own confidence as `agent_conf`."""
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if (variant is None or r.get("variant") == variant) and r["output"]:
            rows.append({"accession": r["accession"], "agent": r["output"]["score"],
                         "agent_conf": r["output"]["confidence"]})
    df = pl.DataFrame(rows, schema={"accession": pl.String, "agent": pl.Float64,
                                    "agent_conf": pl.Float64})
    return df if with_confidence else df.drop("agent_conf")
