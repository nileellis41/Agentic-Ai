"""H9 arm around the loop: the seeded sample, run-to-run stability and the report."""

from __future__ import annotations

import random
from dataclasses import dataclass
from statistics import mean

import polars as pl

from tc.agents.agentic_analyst import AgentArmSummary, AgentRun
from tc.audit.stats import hit_rate, information_coefficient


class SampleShortfallError(RuntimeError):
    pass


def draw_sample(events: pl.DataFrame, n: int, seed: int) -> pl.DataFrame:
    """Half pre and half post cutoff, spread evenly across years. No holdout rows.

    Needs the router's `period` column. A shortfall raises, since a smaller or lopsided sample
    would change the pre-registered design.
    """
    usable = events.filter(~pl.col("holdout") & pl.col("exclude_reason").is_null())
    picked: list[pl.DataFrame] = []
    for period in ("pre", "post"):
        part = usable.filter(pl.col("period") == period).sort("symbol", "decision_ts")
        if part.height < n // 2:
            raise SampleShortfallError(f"{part.height} {period} events; {n // 2} needed")
        picked.append(_spread_by_year(part, n // 2, random.Random(f"{seed}-{period}")))
    return pl.concat(picked).sort("decision_ts", "symbol")


def _spread_by_year(part: pl.DataFrame, n: int, rng: random.Random) -> pl.DataFrame:
    """Round-robin across years, in a random order within each year."""
    years = part.with_row_index("_i").with_columns(pl.col("decision_ts").dt.year().alias("_y"))
    queues = {
        y: rng.sample(ids, len(ids))
        for y, ids in sorted(
            (y, g["_i"].to_list()) for (y,), g in years.group_by("_y")
        )
    }
    chosen: list[int] = []
    while len(chosen) < n:
        for queue in queues.values():
            if queue and len(chosen) < n:
                chosen.append(queue.pop())
    return part[sorted(chosen)]


@dataclass(frozen=True)
class Stability:
    events: int
    mean_abs_deviation: float
    direction_flip_rate: float
    failed_runs: int


def stability(repeats: list[list[AgentRun]]) -> Stability:
    """Spread across uncached repeats of identical inputs: repeats[event][attempt]."""
    if not repeats:
        raise ValueError("no repeats")
    deviations: list[float] = []
    flips = failed = 0
    for runs in repeats:
        scores = [r.output.score for r in runs if r.output is not None]
        failed += len(runs) - len(scores)
        if len(scores) < 2:
            continue
        center = mean(scores)
        deviations.append(mean(abs(s - center) for s in scores))
        flips += len({s > 0 for s in scores}) > 1
    return Stability(
        events=len(repeats),
        mean_abs_deviation=mean(deviations) if deviations else 0.0,
        direction_flip_rate=flips / len(repeats),
        failed_runs=failed,
    )


def year_sample(events: pl.DataFrame, year: int) -> pl.DataFrame:
    """Every usable event decided in one year. No cutoff, so `period` is the year itself."""
    usable = events.filter(
        ~pl.col("holdout") & pl.col("exclude_reason").is_null()
        & (pl.col("decision_ts").dt.year() == year)
    )
    if usable.is_empty():
        raise SampleShortfallError(f"no usable events in {year}")
    return usable.with_columns(pl.lit(str(year)).alias("period")).sort("decision_ts", "symbol")


def render_year_section(df: pl.DataFrame, year: int) -> str:
    """Unmasked vs. masked on one year. A single period has no pre/post premium."""

    def show(value: float | None) -> str:
        return "not run" if value is None else f"{value:.4f}"

    u_ic = information_coefficient(df, "score", "ret_reaction")
    m_ic = information_coefficient(df, "masked_score", "ret_reaction")
    both = df.drop_nulls(["score", "masked_score"])
    gap = None if u_ic is None or m_ic is None else u_ic - m_ic
    shift = None if both.is_empty() else both.select(
        (pl.col("score") - pl.col("masked_score")).abs().mean()
    ).item()
    return "\n".join([
        "",
        f"## {year} only: unmasked vs. masked",
        "",
        "One year, so no pre/post premium; the gap below mixes memorization with the",
        "information masking removes.",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Events with both scores | {both.height} |",
        f"| IC, unmasked | {show(u_ic)} |",
        f"| IC, masked | {show(m_ic)} |",
        f"| IC gap, unmasked minus masked | {show(gap)} |",
        f"| Hit rate, unmasked | {show(hit_rate(df, 'score', 'ret_reaction'))} |",
        f"| Hit rate, masked | {show(hit_rate(df, 'masked_score', 'ret_reaction'))} |",
        f"| Mean absolute score shift from masking | {show(shift)} |",
    ]) + "\n"


def render_report(
    summary: AgentArmSummary,
    premium_fixed: float | None,
    premium_agentic: float | None,
    stability_arm: Stability | None,
    *,
    no_document: int = 0,
) -> str:
    """Unavailable measures print as not run, so a gap can't be read as a zero."""

    def show(value: float | None) -> str:
        return "not run" if value is None else f"{value:.4f}"

    diff = (
        None if premium_fixed is None or premium_agentic is None
        else premium_agentic - premium_fixed
    )
    lines = [
        "# Agentic Analyst arm (H9, exploratory)",
        "",
        "Exploratory: no confirmatory claim. Scores stay out of H1 to H8 and the positions.",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Events | {summary.events} |",
        f"| Skipped, no press release text | {no_document} |",
        f"| Scored | {summary.scored} |",
        f"| Failures by reason | {summary.failures or 'none'} |",
        f"| Events with a leak attempt | {summary.events_with_leak_attempt} |",
        f"| Leak-attempt rate | {summary.leak_attempt_rate:.4f} |",
        f"| Mean tool calls per event | {summary.mean_tool_calls:.2f} |",
        f"| Input / output tokens | {summary.input_tokens} / {summary.output_tokens} |",
        f"| Premium, fixed Analyst | {show(premium_fixed)} |",
        f"| Premium, agentic Analyst | {show(premium_agentic)} |",
        f"| Agentic minus fixed | {show(diff)} |",
    ]
    if stability_arm is None:
        lines.append("| Stability | not run |")
    else:
        lines += [
            f"| Stability, mean absolute deviation | {stability_arm.mean_abs_deviation:.4f} |",
            f"| Stability, direction flip rate | {stability_arm.direction_flip_rate:.4f} |",
            f"| Stability, failed repeats | {stability_arm.failed_runs} |",
        ]
    return "\n".join(lines) + "\n"


VARIANT_LABELS = {
    "score": "Agent, unmasked",
    "masked_score": "Agent, masked",
    "full_score": "All tools, unmasked",
    "full_masked_score": "All tools, masked",
    "quant_score": "Quant sleeve (no LLM)",
    "quant_v2_score": "Quant v2, financials (no LLM)",
}


def render_variant_section(df: pl.DataFrame, columns: list[str]) -> str:
    """Each variant on its own scored events, then on the events every variant scored.

    The paired columns are the comparison: own-event figures differ in sample as well as method.
    """

    def show(value: float | None) -> str:
        return "n/a" if value is None else f"{value:.4f}"

    paired = df.drop_nulls(columns)
    lines = [
        "",
        "## Variants side by side",
        "",
        f"Paired events (every variant scored): {paired.height} of {df.height}.",
        "",
        "| Variant | Scored | IC, own events | Hit rate, own | IC, paired | Hit rate, paired |",
        "|---|---|---|---|---|---|",
    ]
    for col in columns:
        lines.append(
            f"| {VARIANT_LABELS.get(col, col)} | {df[col].drop_nulls().len()} "
            f"| {show(information_coefficient(df, col, 'ret_reaction'))} "
            f"| {show(hit_rate(df, col, 'ret_reaction'))} "
            f"| {show(information_coefficient(paired, col, 'ret_reaction'))} "
            f"| {show(hit_rate(paired, col, 'ret_reaction'))} |"
        )
    return "\n".join(lines) + "\n"
