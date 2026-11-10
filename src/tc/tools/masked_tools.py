"""Tools for masked agentic runs: locked to the event's symbol, relative offsets, masked results.

There is no symbol or date input, so a tool call cannot undo the masking.
"""

from __future__ import annotations

import polars as pl
from pydantic import BaseModel, Field

from tc.audit.mask import mask
from tc.tools.data_tools import _Input, _read
from tc.tools.registry import ToolContext, ToolNotFoundError, ToolRegistry, ToolSpec


class QuartersBack(_Input):
    quarters_back: int = Field(ge=1, le=12)


class RecentDays(_Input):
    days: int = Field(ge=1, le=250)


class MaskedRelease(BaseModel):
    quarters_back: int
    text: str
    truncated: bool


class SurpriseRow(BaseModel):
    quarters_ago: int
    eps_surprise_pct: float | None
    revenue_surprise_pct: float | None


class Surprises(BaseModel):
    rows: list[SurpriseRow]


class RecentReturns(BaseModel):
    returns: list[float | None]  # oldest first; no dates
    holdout_rows_withheld: int


def _locked_symbol(ctx: ToolContext) -> str:
    if ctx.event_symbol is None or ctx.mask_meta is None:
        raise RuntimeError("masked tools need event_symbol and mask_meta in the context")
    return ctx.event_symbol


def prior_release(req: QuartersBack, ctx: ToolContext) -> MaskedRelease:
    """The Nth release before the current one, masked."""
    symbol = _locked_symbol(ctx)
    df = _read(ctx, "edgar_8k", symbol).filter(
        (pl.col("exhibit_status") == "ok") & (pl.col("acceptance_et") < ctx.decision_ts)
    ).sort("acceptance_et", descending=True)
    # row 0 is the release under analysis, already in the document
    if df.height <= req.quarters_back:
        raise ToolNotFoundError(f"no release {req.quarters_back} quarters back")
    text: str = df["text"][req.quarters_back]
    assert ctx.mask_meta is not None
    masked = mask(text, ctx.mask_meta)
    return MaskedRelease(
        quarters_back=req.quarters_back, text=masked[: ctx.max_chars],
        truncated=len(masked) > ctx.max_chars,
    )


def past_surprises(req: QuartersBack, ctx: ToolContext) -> Surprises:
    """Earlier EPS and revenue surprises as percentages, with no dates or dollar levels."""
    symbol = _locked_symbol(ctx)
    df = _read(ctx, "fmp_earnings", symbol).filter(
        pl.col("date") < ctx.decision_ts.date()
    ).sort("date", descending=True).head(req.quarters_back)

    def pct(actual: float | None, estimate: float | None) -> float | None:
        return None if actual is None or not estimate else (actual - estimate) / abs(estimate) * 100

    return Surprises(rows=[
        SurpriseRow(
            quarters_ago=i + 1,
            eps_surprise_pct=pct(r["eps_actual"], r["eps_estimated"]),
            revenue_surprise_pct=pct(r["revenue_actual"], r["revenue_estimated"]),
        )
        for i, r in enumerate(df.to_dicts())
    ])


def recent_returns(req: RecentDays, ctx: ToolContext) -> RecentReturns:
    """Daily returns before the decision date, oldest first, with holdout-year rows withheld."""
    symbol = _locked_symbol(ctx)
    df = (
        _read(ctx, "prices", symbol).sort("date")
        .with_columns(pl.col("close").pct_change().alias("ret"))
        .filter(pl.col("date") < ctx.decision_ts.date())
        .tail(req.days)
    )
    visible = df.filter(pl.col("date").dt.year() != ctx.holdout_year)
    return RecentReturns(
        returns=visible["ret"].to_list(), holdout_rows_withheld=df.height - visible.height,
    )


def masked_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for name, description, input_model, output_model, fn in (
        ("prior_release", "Read this company's release from N quarters back, anonymized.",
         QuartersBack, MaskedRelease, prior_release),
        ("past_surprises", "This company's EPS and revenue surprises for the last N quarters.",
         QuartersBack, Surprises, past_surprises),
        ("recent_returns", "This company's daily stock returns for the last N trading days.",
         RecentDays, RecentReturns, recent_returns),
    ):
        registry.register(ToolSpec(name, "data", description, input_model, output_model, fn))
    return registry
