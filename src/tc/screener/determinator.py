"""Stage 2 (LLM determinator) and Stage 3 (deterministic verdict).

The prompt and schema are the user's spec (2026-11-17). Two departures, both stated in the
prompt: the payload's fields are what the project holds (no earnings-call transcripts: the
earnings press release stands in), and a field with no data says "unavailable" rather than
being left out or filled in (rule 6). The reply is validated strictly; a reply that fails twice
is a counted failure, never salvaged. Stage 3 recomputes the composite from the sub-scores and
re-derives the verdict, so the LLM's own arithmetic and routing are logged but never used.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from tc.screener.config import DeterminatorSettings

Flag = Literal["NONE", "DILUTION_OR_OFFERING_RISK", "EARNINGS_WITHIN_BUFFER",
               "LOW_QUALITY_ONE_TIME_BEAT", "REGULATORY_OR_BINARY_EVENT",
               "EXTENDED_PARABOLIC_MOVE"]
Verdict = Literal["APPROVE_SETUP", "WATCHLIST_ONLY", "REJECT"]
CATEGORIES = ("catalyst_durability", "fundamental_quality", "narrative_and_sector_alignment",
              "risk_and_headline_hygiene")

SYSTEM = """You are a deterministic quantitative-qualitative equity trade evaluator.
All incoming tickers have ALREADY passed strict quantitative trend, liquidity, volatility, and growth screens. Do NOT penalize a stock for missing raw price metrics; evaluate ONLY the qualitative context and normalized summary provided.
A context field marked "unavailable" means the data was not available at decision time; do not guess its content. "earnings_release_highlights" is an excerpt of the company's latest earnings press release (no call transcript is available). Headline ages are given relative to the decision time.

### EVALUATION RUBRIC (1 to 5 Scale per Category)
1. catalyst_durability (Weight: 35%)
   - 1: No catalyst, stale news, or sympathy bounce only.
   - 3: Routine earnings beat or minor product update.
   - 5: Multi-quarter structural tailwind, major guidance raise, or dominant product cycle.
2. fundamental_quality (Weight: 30%)
   - 1: One-time accounting/tax beat or contracting margins.
   - 3: In-line growth with stable operating margins.
   - 5: Accelerating top-line revenue and EPS paired with expanding margins.
3. narrative_and_sector_alignment (Weight: 20%)
   - 1: Lagging or out-of-favor industry group.
   - 3: Neutral market correlation.
   - 5: Clear thematic leader in a top-performing sector.
4. risk_and_headline_hygiene (Weight: 15%)
   - 1: Active SEC probe, secondary offering/dilution overhang, or binary event risk.
   - 3: Minor headline noise with manageable risk.
   - 5: Clean tape with clear institutional accumulation.

### DISQUALIFYING FLAGS
Check for hard disqualifiers. Select ["NONE"] if none apply. If ANY other flag is present, final_verdict MUST be "REJECT":
- DILUTION_OR_OFFERING_RISK
- EARNINGS_WITHIN_BUFFER
- LOW_QUALITY_ONE_TIME_BEAT
- REGULATORY_OR_BINARY_EVENT
- EXTENDED_PARABOLIC_MOVE

### COMPOSITE SCORE & ROUTING RULES
Calculate composite_score = (catalyst_durability * 0.35) + (fundamental_quality * 0.30) + (narrative_and_sector_alignment * 0.20) + (risk_and_headline_hygiene * 0.15).

- APPROVE_SETUP: composite_score >= 4.0 AND all rubric categories >= 3 AND disqualifying_flags == ["NONE"]
- WATCHLIST_ONLY: composite_score between 3.0 and 3.99 AND all rubric categories >= 3 AND disqualifying_flags == ["NONE"]
- REJECT: composite_score < 3.0 OR any rubric category <= 2 OR disqualifying_flags != ["NONE"]

### OUTPUT
Reply with ONE JSON object and nothing else, with exactly these keys:
{"ticker": str, "rubric_scores": {"catalyst_durability": 1-5, "fundamental_quality": 1-5, "narrative_and_sector_alignment": 1-5, "risk_and_headline_hygiene": 1-5}, "disqualifying_flags": [flag, ...], "composite_score": number, "key_thesis_summary": "max 2 sentences", "final_verdict": "APPROVE_SETUP" | "WATCHLIST_ONLY" | "REJECT"}"""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RubricScores(_Strict):
    catalyst_durability: int = Field(ge=1, le=5)
    fundamental_quality: int = Field(ge=1, le=5)
    narrative_and_sector_alignment: int = Field(ge=1, le=5)
    risk_and_headline_hygiene: int = Field(ge=1, le=5)


class DeterminatorEval(_Strict):
    ticker: str
    rubric_scores: RubricScores
    disqualifying_flags: list[Flag] = Field(min_length=1)
    composite_score: float
    key_thesis_summary: str = Field(max_length=600)
    final_verdict: Verdict

    @field_validator("disqualifying_flags")
    @classmethod
    def _none_alone(cls, v: list[str]) -> list[str]:
        if "NONE" in v and len(v) > 1:
            raise ValueError('"NONE" cannot be combined with another flag')
        return v


class FinalVerdict(BaseModel):
    """Stage 3 output, with the LLM's own numbers kept for the drift count."""
    composite_score: float
    final_verdict: Verdict
    llm_composite_score: float
    llm_verdict: Verdict
    min_category: int
    flags: list[str]


def enforce_deterministic_verdict(ev: DeterminatorEval, s: DeterminatorSettings) -> FinalVerdict:
    scores = ev.rubric_scores.model_dump()
    exact = round(sum(scores[k] * s.weights[k] for k in CATEGORIES), 4)
    has_flag = any(f != "NONE" for f in ev.disqualifying_flags)
    lowest = min(scores.values())
    if has_flag or lowest < s.min_category_score or exact < s.watchlist_min_score:
        verdict: Verdict = "REJECT"
    elif exact >= s.approve_min_score:
        verdict = "APPROVE_SETUP"
    else:
        verdict = "WATCHLIST_ONLY"
    return FinalVerdict(composite_score=exact, final_verdict=verdict,
                        llm_composite_score=ev.composite_score, llm_verdict=ev.final_verdict,
                        min_category=lowest, flags=list(ev.disqualifying_flags))


def build_messages(payload: dict[str, Any]) -> list[dict[str, str]]:
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(payload, indent=1, ensure_ascii=False)}]
