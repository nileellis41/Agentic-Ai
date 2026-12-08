"""Stub backend for dry runs: deterministic per prompt, valid answers pass the node's checks,
bad replies at the set rates."""

from __future__ import annotations

from tc.agents.llm_nodes import parse_answer, text_features_spec
from tc.llm.stub import StubBackend


def test_stub_answers_are_valid_deterministic_and_bad_at_the_set_rates() -> None:
    spec = text_features_spec("decision_ts")
    stub = StubBackend([(spec.template.system[:60], spec.schema)], seed=5, invalid_rate=0.1,
                       cutoff_rate=0.05)
    docs = "\n".join(f"Sentence number {i} about the business." for i in range(30))
    valid = invalid = cut = 0
    for i in range(2000):
        msgs = [{"role": "system", "content": spec.template.system},
                {"role": "user", "content": f"Company: T{i}\n\nDocuments:\n{docs}"}]
        out = stub.complete(msgs)
        assert stub.complete(msgs) == out  # same prompt, same reply
        ans, why = parse_answer(out.text, spec.schema, docs)
        valid += ans is not None
        invalid += ans is None
        cut += out.finish_reason == "length"
    assert abs(invalid / 2000 - 0.15) < 0.03 and abs(cut / 2000 - 0.05) < 0.02
