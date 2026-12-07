"""The three quant books of docs/portfolio_prereg.md as agents v2 graph nodes.

Evidence lists and signs are copied from the pre-registration; change them only through a new
pre-registration. Column names are the inputs each book's data step must produce.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from tc.agents.bear import make_bear
from tc.agents.bull import make_bull
from tc.agents.cases import EvidenceSpec, Scaler
from tc.agents.messages import PMDecision
from tc.agents.pm import Book, PMParams, make_pm
from tc.control.event_graph import EventNodes, Rules

S = EvidenceSpec

# Book E: day-1 continuation. Bull = positive values, Bear = the same items negated.
# Surprise items dropped by the prereg amendment of 2026-12-06 (not point-in-time / restricted).
E_ITEMS = (
    S("react_norm", 1, "reaction-day return / 8-quarter historical move std: continuation"),
    S("ret_20d_pre", 1, "20-day return before the event"),
)
E_BULL = E_ITEMS
E_BEAR = tuple(S(s.column, -1, s.why) for s in E_ITEMS)

# Book O: options vol. Bull = long vol.
O_BULL = (
    S("fcst_over_implied", 1, "step A forecast move / implied move"),
    S("vix_chg_5d", 1, "VIX 5-day change"),
    S("term_slope", 1, "back minus front IV: a cheap front month favours long vol"),
)
O_BEAR = (*(S(s.column, -1, s.why) for s in O_BULL),
          S("implied_hist_ratio", 1, "implied / 8-quarter historical move: rich = sell"))

# Book H: high yield. Bull = stay in HY.
H_BULL = (
    S("spread_level", 1, "wide spread = more carry"),
    S("spread_chg_4w", -1, "tightening"),
    S("hy_trend", 1, "HY total return vs its 40-week average"),
    S("vix_chg_4w", -1, "VIX falling"),
)
H_BEAR = (*(S(s.column, -s.sign, s.why) for s in H_BULL),
          S("vix_level", 1, "VIX level"), S("move_level", 1, "MOVE level (rates vol)"))

SPECS: dict[Book, tuple[tuple[EvidenceSpec, ...], tuple[EvidenceSpec, ...]]] = {
    "equity": (E_BULL, E_BEAR), "options": (O_BULL, O_BEAR), "hy": (H_BULL, H_BEAR),
}


def columns(book: Book) -> list[str]:
    bull, bear = SPECS[book]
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
    bull_specs, bear_specs = SPECS[book]
    return EventNodes(
        gate=gate,
        bull=make_bull(bull_specs, scaler, asof_col=asof_col),
        bear=make_bear(bear_specs, scaler, asof_col=asof_col),
        pm=make_pm(params), risk=quant_risk(book), audit=no_llm_audit,
    )
