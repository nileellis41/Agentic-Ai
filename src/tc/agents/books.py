"""The three quant books of docs/portfolio_prereg.md as agents v2 graph nodes.

Evidence lists and signs live in the decision register (books.<book>.bull_evidence /
bear_evidence), copied from the pre-registration. Column names are the inputs each book's data
step must produce.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import decisions
from tc.agents.bear import make_bear
from tc.agents.bull import make_bull
from tc.agents.cases import EvidenceSpec, Scaler
from tc.agents.messages import PMDecision
from tc.agents.pm import Book, PMParams, make_pm
from tc.control.event_graph import EventNodes, Rules

S = EvidenceSpec

# What each evidence column measures (description only; columns and signs are in the register).
# Book E surprise items were dropped by the prereg amendment of 2026-12-06.
WHY = {
    "react_norm": "reaction-day return / 8-quarter historical move std: continuation",
    "ret_20d_pre": "20-day return before the event",
    "fcst_over_implied": "step A forecast move / implied move",
    "vix_chg_5d": "VIX 5-day change",
    "term_slope": "back minus front IV: a cheap front month favours long vol",
    "implied_hist_ratio": "implied / 8-quarter historical move: rich = sell",
    "spread_level": "wide spread = more carry",
    "spread_chg_4w": "tightening",
    "hy_trend": "HY total return vs its 40-week average",
    "vix_chg_4w": "VIX falling",
    "vix_level": "VIX level",
    "move_level": "MOVE level (rates vol)",
}


def _specs(book: Book, side: str) -> tuple[EvidenceSpec, ...]:
    items = decisions.get(f"books.{book}.{side}_evidence")
    return tuple(S(str(col), int(sign), WHY.get(str(col), "")) for col, sign in items)


def specs(book: Book) -> tuple[tuple[EvidenceSpec, ...], tuple[EvidenceSpec, ...]]:
    """(Bull specs, Bear specs) for one book, from the register."""
    return _specs(book, "bull"), _specs(book, "bear")


def columns(book: Book) -> list[str]:
    bull, bear = specs(book)
    return sorted({s.column for s in (*bull, *bear)})


def _num(v: Any) -> float | None:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return float(v)


def make_highvol_gate(
    vix_threshold: float, *, ratio_threshold: float | None = None,
    vix_col: str = "vix", ratio_col: str = "implied_hist_ratio",
) -> Callable[[dict[str, Any]], tuple[bool, str]]:
    """Condition 1: VIX at or above its threshold. Condition 2 (options only): implied move /
    historical move at or above its threshold. A null input fails the gate, with the reason."""
    def gate(event: dict[str, Any]) -> tuple[bool, str]:
        vix = _num(event.get(vix_col))
        if vix is None:
            return False, "missing_vix"
        if vix < vix_threshold:
            return False, f"vix {vix:.1f} < {vix_threshold:.1f}"
        if ratio_threshold is not None:
            ratio = _num(event.get(ratio_col))
            if ratio is None:
                return False, "missing_ratio"
            if ratio < ratio_threshold:
                return False, f"implied/hist {ratio:.2f} < {ratio_threshold:.2f}"
        return True, "high vol"
    return gate


class RiskBoundsError(ValueError):
    pass


RiskFn = Callable[[dict[str, Any], PMDecision, Rules], tuple[float, str | None]]


def quant_risk(book: Book) -> RiskFn:
    """The quant Risk Manager: hard bounds only. Book-level gross limits are the book builder's.

    Nothing beyond the pre-registration is added here, so it passes the PM's size through.
    """
    def risk(event: dict[str, Any], decision: PMDecision, rules: Rules) -> tuple[float, str | None]:
        size = decision.requested_size
        if book == "hy" and not 0.0 <= size <= 1.0:
            raise RiskBoundsError(f"HY weight {size} outside [0, 1]")
        return size, None
    return risk


def no_llm_audit(event: dict[str, Any]) -> float:
    """Quant evidence carries no memorization risk: the contamination multiplier is 1."""
    return 1.0


def make_nodes(
    book: Book, scaler: Scaler, params: PMParams,
    gate: Callable[[dict[str, Any]], tuple[bool, str]], *, asof_col: str,
) -> EventNodes:
    if params.book != book:
        raise ValueError(f"PM params are for {params.book}, not {book}")
    bull_specs, bear_specs = specs(book)
    return EventNodes(
        gate=gate,
        bull=make_bull(bull_specs, scaler, asof_col=asof_col),
        bear=make_bear(bear_specs, scaler, asof_col=asof_col),
        pm=make_pm(params), risk=quant_risk(book), audit=no_llm_audit,
    )
