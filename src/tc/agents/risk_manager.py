"""Phase 6 Risk Manager: rule-based scenario playbook and the position formula. No LLM by default.

Scenarios outside the five playbook rows, such as a beat with maintained guidance, are
`unclassified` and take no trade. The rows do not cover them, so no size is assumed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from tc.agents.messages import GuidanceChange

Scenario = Literal[
    "beat_and_raise", "cut_or_miss", "mixed", "non_recurring", "macro_same_day", "unclassified"
]
NoTrade = Literal["below_band", "unclassified", "contaminated", "missing_input"]


class RiskParams(BaseModel):
    """Fitted or set before results. `band` comes from calibration_window only (rule 9)."""

    model_config = ConfigDict(frozen=True)

    target_vol: float = Field(gt=0)
    band: float = Field(ge=0)
    mixed_band_multiplier: float = Field(ge=1)
    halve_multiplier: float = Field(gt=0, le=1)


class Position(BaseModel):
    """Every multiplier is stored, so each position can be broken down in a report."""

    model_config = ConfigDict(frozen=True)

    symbol: str
    decision_ts: datetime
    scenario: Scenario
    s: float | None
    band: float
    vol_adj: float | None
    m_scen: float | None
    m_contam: float | None
    position: float
    no_trade: NoTrade | None


def classify_scenario(
    *,
    guidance: GuidanceChange,
    eps_surprise: float,
    revenue_surprise: float,
    non_recurring: bool,
    macro_same_day: bool,
) -> Scenario:
    """Macro and non-recurring override the result. Tone is not an input (see open items)."""
    if macro_same_day:
        return "macro_same_day"
    if non_recurring:
        return "non_recurring"
    if eps_surprise > 0 and (revenue_surprise < 0 or guidance in ("lowered", "withdrawn")):
        return "mixed"
    if guidance in ("lowered", "withdrawn") or eps_surprise < 0:
        return "cut_or_miss"
    if eps_surprise > 0 and revenue_surprise > 0 and guidance == "raised":
        return "beat_and_raise"
    return "unclassified"


def scenario_multiplier(scenario: Scenario, params: RiskParams) -> float | None:
    if scenario == "unclassified":
        return None
    return params.halve_multiplier if scenario in ("non_recurring", "macro_same_day") else 1.0


def effective_band(scenario: Scenario, params: RiskParams) -> float:
    return params.band * (params.mixed_band_multiplier if scenario == "mixed" else 1.0)


def scale_residual(residual: float, scale: float) -> float:
    """Residual scaled to [-1, 1]. `scale` is fit on calibration_window."""
    return max(-1.0, min(1.0, residual / scale))


def size_position(
    *,
    symbol: str,
    decision_ts: datetime,
    scenario: Scenario,
    s: float | None,
    ewma_vol: float | None,
    m_contam: float | None,
    params: RiskParams,
) -> Position:
    """position = sign(s) * |s| * vol_adj * m_scen * m_contam, or zero with the reason recorded."""
    band = effective_band(scenario, params)
    vol_adj = None if not ewma_vol else params.target_vol / ewma_vol
    m_scen = scenario_multiplier(scenario, params)

    def result(position: float, no_trade: NoTrade | None) -> Position:
        return Position(
            symbol=symbol, decision_ts=decision_ts, scenario=scenario, s=s, band=band,
            vol_adj=vol_adj, m_scen=m_scen, m_contam=m_contam, position=position, no_trade=no_trade,
        )

    if s is None or vol_adj is None or m_contam is None:
        return result(0.0, "missing_input")
    if m_scen is None:
        return result(0.0, "unclassified")
    if abs(s) < band:
        return result(0.0, "below_band")
    if m_contam == 0:
        return result(0.0, "contaminated")
    return result(s * vol_adj * m_scen * m_contam, None)
