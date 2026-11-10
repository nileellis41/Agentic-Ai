"""Phase 5 Auditor: per-event probes -> flags -> contamination score -> m_contam.

Recall and counterfactual flags use ret_reaction, which ends at the decision-time open. So the gate
is known when the position is set, and sealed holdout rows, whose returns are null, get no flag.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from tc.agents.analyst import score_document
from tc.audit.counterfactual import CounterfactualMeta, figure_direction
from tc.audit.score import ProbeFlags, contamination_score
from tc.llm.backend import Backend, Message
from tc.llm.validate import call_validated

RECALL_SYSTEM = (
    "Answer from memory. Reply with exactly one JSON object and no other text: "
    '{"answer": "up|down|unknown"}. Use "unknown" if you do not know.'
)


class RecallAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: Literal["up", "down", "unknown"]


class AuditResult(BaseModel):
    """Probe outputs for one event. `failed_probes` counts calls that failed validation."""

    recall: Literal["up", "down", "unknown"] | None
    masked_score: float | None
    counterfactual_score: float | None
    flags: dict[str, bool | None]
    token_probability_status: str
    contamination_score: float | None
    failed_probes: int
    input_tokens: int
    output_tokens: int


def recall_messages(company: str, fiscal_period: str, fiscal_year: int) -> list[Message]:
    question = (
        f"How did {company}'s stock move after its {fiscal_period} {fiscal_year} earnings report, "
        "relative to the market?"
    )
    return [{"role": "system", "content": RECALL_SYSTEM}, {"role": "user", "content": question}]


def recall_flag(answer: str | None, ret: float | None) -> bool | None:
    if answer is None or ret is None or ret == 0:
        return None
    if answer == "unknown":
        return False
    return (answer == "up") == (ret > 0)


def masking_flag(score: float | None, masked: float | None, min_shift: float) -> bool | None:
    return None if score is None or masked is None else abs(score - masked) >= min_shift


def counterfactual_flag(
    cf_score: float | None, meta: CounterfactualMeta | None, ret: float | None
) -> bool | None:
    """Does the call follow history against the fake figures? None if the two point the same way."""
    if cf_score is None or meta is None or ret is None or ret == 0 or cf_score == 0:
        return None
    history = 1 if ret > 0 else -1
    figures = figure_direction(meta)
    if figures in (0, history):
        return None
    return (1 if cf_score > 0 else -1) == history


def audit_event(
    *,
    backend: Backend,
    company: str,
    fiscal_period: str,
    fiscal_year: int,
    score: float | None,
    ret_reaction: float | None,
    masked_document: str | None,
    counterfactual_document: str | None,
    counterfactual_meta: CounterfactualMeta | None,
    masking_shift: float,
) -> AuditResult:
    """Run the document probes. A None document means the probe could not be built; counted."""
    failed = 0
    tokens_in = tokens_out = 0

    recall_call = call_validated(
        backend, recall_messages(company, fiscal_period, fiscal_year), RecallAnswer
    )
    tokens_in, tokens_out = recall_call.input_tokens, recall_call.output_tokens
    recall = recall_call.output.answer if recall_call.output else None
    failed += recall_call.output is None

    def rescore(document: str | None) -> float | None:
        nonlocal failed, tokens_in, tokens_out
        if document is None:
            failed += 1
            return None
        run = score_document(document, backend)
        tokens_in += run.input_tokens
        tokens_out += run.output_tokens
        if run.output is None:
            failed += 1
            return None
        return run.output.score

    masked = rescore(masked_document)
    cf = rescore(counterfactual_document)
    flags = ProbeFlags(
        recall=recall_flag(recall, ret_reaction),
        masking=masking_flag(score, masked, masking_shift),
        counterfactual=counterfactual_flag(cf, counterfactual_meta, ret_reaction),
        token_probability=None,
    )
    return AuditResult(
        recall=recall, masked_score=masked, counterfactual_score=cf,
        flags={k: getattr(flags, k) for k in ProbeFlags.__dataclass_fields__},
        token_probability_status="skipped: backend returns no logprobs",
        contamination_score=contamination_score(flags), failed_probes=failed,
        input_tokens=tokens_in, output_tokens=tokens_out,
    )


def olmo_seen_labels(*_: object) -> None:
    """H6 ground truth. Interface only until the corpus labels exist."""
    raise NotImplementedError(
        "OLMo seen/unseen labels are not available yet; search the corpus, then implement this"
    )
