"""Portfolio Manager (agents v2): concludes from Bull and Bear (docs/portfolio_prereg.md 1-3).

`net = bull.score - bear.score`. The rule per book is fixed in the pre-registration; the only
fitted number is `band` (median |net| over the fit window, `fit_band`). `pm_limits` switches the
PM's own caps (name cap, max weekly HY change) for the rules on/off study.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from statistics import median
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

import decisions
from tc.agents.messages import Case, PMDecision
from tc.control.event_graph import Rules

Book = Literal["equity", "options", "hy"]


def _reg(key: str) -> Any:  # noqa: ANN401
    """A parameter left out of the constructor is read from the register (pm.<book>.<name>)."""
    return Field(default_factory=lambda: decisions.get(key))


class PMParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    book: Book
    band: float = Field(ge=0)
    # equity
    daily_risk: float = _reg("pm.equity.daily_risk")      # daily risk per position
    vol_col: str = _reg("pm.equity.vol_col")              # the name's daily vol, decimal
    name_cap: float = _reg("pm.equity.name_cap")          # pm_limits: max share of book per name
    # options
    premium_at_risk: float = _reg("pm.options.premium_at_risk")  # share of book per trade
    # hy
    max_change: float = _reg("pm.hy.max_change")          # pm_limits: max weekly HY weight change


def _flat(net: float, why: str) -> PMDecision:
    return PMDecision(direction="flat", net=net, requested_size=0.0, reason=why)


def _equity(p: PMParams, event: dict[str, Any], net: float, rules: Rules) -> PMDecision:
    if abs(net) < p.band:
        return _flat(net, f"|net| {abs(net):.3f} below band {p.band:.3f}")
    vol = event.get(p.vol_col)
    if vol is None or (isinstance(vol, float) and math.isnan(vol)) or vol <= 0:
        return _flat(net, f"missing_input: {p.vol_col}")
    size = p.daily_risk / vol
    capped = rules.pm_limits and size > p.name_cap
    if capped:
        size = p.name_cap
    side = "long" if net > 0 else "short"
    return PMDecision(direction=side, net=net, requested_size=size,
                      reason=f"{side}: net {net:+.3f} vs band {p.band:.3f}; size "
                             f"{p.daily_risk:.3%}/vol {vol:.4f}{' capped' if capped else ''}")


def _options(p: PMParams, net: float) -> PMDecision:
    if net >= p.band:
        return PMDecision(direction="long", net=net, requested_size=p.premium_at_risk,
                          reason=f"long ATM straddle: net {net:+.3f} >= band {p.band:.3f}")
    if net <= -p.band:
        return PMDecision(direction="short", net=net, requested_size=p.premium_at_risk,
                          reason=f"short iron fly (wings +/-1 implied move): net {net:+.3f}")
    return _flat(net, f"|net| {abs(net):.3f} below band {p.band:.3f}")


def _hy(p: PMParams, event: dict[str, Any], net: float, rules: Rules,
        weights: dict[str, float]) -> PMDecision:
    if net >= 0:
        d = "risk_on"
    elif net > -p.band:
        d = "hold"
    else:
        d = "risk_off"
    w = float(weights[d])
    target = w
    prev = event.get("prev_weight")
    if rules.pm_limits and prev is not None:
        w = min(max(w, prev - p.max_change), prev + p.max_change)
    note = "" if w == target else f" (target {target:.1f}, limited from {prev:.1f})"
    return PMDecision(direction=d, net=net, requested_size=w,
                      reason=f"HY weight {w:.1f}, rest Treasury 3-7y: net {net:+.3f}, "
                             f"band {p.band:.3f}{note}")


def make_pm(p: PMParams) -> Callable[[dict[str, Any], Case, Case, Rules], PMDecision]:
    weights = decisions.get("pm.hy.weights") if p.book == "hy" else {}

    def pm(event: dict[str, Any], bull: Case, bear: Case, rules: Rules) -> PMDecision:
        net = bull.score - bear.score
        if not bull.evidence and not bear.evidence:
            if p.book == "hy" and event.get("prev_weight") is not None:
                prev = float(event["prev_weight"])
                return PMDecision(direction="hold", net=0.0, requested_size=prev,
                                  reason="missing_input: all evidence null, weight unchanged")
            return _flat(0.0, "missing_input: all evidence null")
        if p.book == "equity":
            return _equity(p, event, net, rules)
        if p.book == "options":
            return _options(p, net)
        return _hy(p, event, net, rules, weights)

    return pm


def fit_band(
    rows: Iterable[dict[str, Any]],
    bull: Callable[[dict[str, Any]], Case],
    bear: Callable[[dict[str, Any]], Case],
) -> float:
    """Median |net| over fit-window rows with any evidence (a stated statistic, not a search)."""
    nets = []
    for r in rows:
        b, s = bull(r), bear(r)
        if b.evidence or s.evidence:
            nets.append(abs(b.score - s.score))
    if not nets:
        raise ValueError("no fit rows with evidence: cannot set the band")
    return float(median(nets))
