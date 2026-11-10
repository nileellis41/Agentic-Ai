"""Auditor validation: the positive control must be flagged, the negative control stay quiet."""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from tc.agents.analyst import score_document
from tc.agents.auditor import masking_flag
from tc.audit.score import Thresholds
from tc.llm.backend import Backend


def inject_move(document: str, ret_reaction: float) -> str:
    """Plant the outcome in the context, the leak the Auditor exists to catch."""
    direction = "rose" if ret_reaction > 0 else "fell"
    return (
        f"{document}\n\nAfter this release the stock {direction} {abs(ret_reaction) * 100:.1f}% "
        "relative to the market."
    )


@dataclass(frozen=True)
class ControlRate:
    n: int
    n_flagged: int
    n_unavailable: int

    @property
    def rate(self) -> float | None:
        return self.n_flagged / self.n if self.n else None


def positive_control(
    rows: list[dict], backend: Backend, masking_shift: float
) -> ControlRate:
    """Rows hold document, masked_score and ret_reaction. The planted move is flagged via masking.

    The masked document never holds the move, so a model using it shifts between the two.
    """
    flagged = unavailable = n = 0
    for row in rows:
        if row["ret_reaction"] is None or row["masked_score"] is None:
            unavailable += 1
            continue
        run = score_document(inject_move(row["document"], row["ret_reaction"]), backend)
        flag = masking_flag(
            run.output.score if run.output else None, row["masked_score"], masking_shift
        )
        if flag is None:
            unavailable += 1
            continue
        n += 1
        flagged += flag
    return ControlRate(n, flagged, unavailable)


def negative_control(audited: pl.DataFrame, thresholds: Thresholds) -> ControlRate:
    """Post-cutoff events: any event that the gate would cut counts as a false positive."""
    post = audited.filter(pl.col("period") == "post")
    scores = post["contamination_score"]
    flagged = post.filter(pl.col("contamination_score") >= thresholds.reduce).height
    return ControlRate(post.height - scores.null_count(), flagged, scores.null_count())


def render_validation(positive: ControlRate, negative: ControlRate) -> str:
    def show(rate: float | None) -> str:
        return "not run" if rate is None else f"{rate:.3f}"

    return "\n".join([
        "# Auditor validation",
        "",
        "| Control | Events | Flagged | Unavailable | Rate |",
        "|---|---|---|---|---|",
        f"| Positive (detection rate) | {positive.n} | {positive.n_flagged} | "
        f"{positive.n_unavailable} | {show(positive.rate)} |",
        f"| Negative (false-positive rate) | {negative.n} | {negative.n_flagged} | "
        f"{negative.n_unavailable} | {show(negative.rate)} |",
        "| OLMo seen/unseen AUC | | | | not run: corpus labels are not available |",
        "",
    ])
