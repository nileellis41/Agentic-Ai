"""LLM role v2: the three LLM nodes in the agents v2 graph. A fake LLM client returns fixed JSON;
nothing calls a model. Register values set here are test values, not Nile's decisions."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

import decisions
from tc.agents.llm_nodes import (
    NEAR_DUP_MEASURE,
    PROMPTS,
    ActionMapError,
    Doc,
    MarketDataInPromptError,
    PromptNotCountedError,
    SealedYearError,
    Template,
    TokenTable,
    alert_action,
    build_alert_explainer,
    build_event_classifier,
    build_text_features,
    check_text_only,
    classifier_action,
    cleaned_sentence_diff,
    enum_schema,
    features_schema,
    filing_items,
    missing_quotes,
    number_table_span,
    parse_answer,
    QuoteRule,
    phrase_paragraphs,
    point_in_time,
    sentence_diff,
    served_models,
    text_features_input,
)
from tc.agents.messages import Case, Evidence, PMDecision
from tc.analysis.text_ic import feature_table
from tc.control.event_graph import RISK_LLM_KEY, EventNodes, LLMNodes, Rules, run_event
from tc.llm.backend import Completion

ASOF = datetime(2024, 5, 3, 16, 0)
SENTINELS = {"close": 987.654, "price": 987.654, "ret_20d_pre": 0.123456, "rv_20": 0.654321,
             "vol20": 0.654321, "vix": 43.21, "implied_move": 0.0777, "react_norm": 3.1415}

CUR_10Q = ("Revenue grew in all segments. We hired a new CFO. "
           "We identified a material weakness in internal control.")
PRIOR_10Q = "Revenue grew in all segments. Our CFO will retire next year."
NEWS = "The company announced a product recall affecting its main line."
EIGHT_K = ("Item 4.02 Non-Reliance on Previously Issued Financial Statements. "
           "The audit committee concluded.")

DOCS = (
    Doc(doc_id="q-2023", kind="10-Q", ticker="ACME", release_ts=datetime(2023, 5, 2, 8),
        text=PRIOR_10Q, sections={"mdna": PRIOR_10Q}),
    Doc(doc_id="q-2024", kind="10-Q", ticker="ACME", release_ts=datetime(2024, 5, 1, 8),
        text=CUR_10Q, sections={"mdna": CUR_10Q, "risk_factors": "Not shown for a 10-Q."},
        prior_doc_id="q-2023", pair_gap="1y"),
    Doc(doc_id="tr-2024", kind="transcript", ticker="ACME", release_ts=datetime(2024, 4, 30, 17),
        text="On the call we said demand was soft in Europe.", fiscal_year=2024, fiscal_quarter=1),
    Doc(doc_id="news-1", kind="news", ticker="ACME", release_ts=datetime(2024, 5, 2, 12),
        text=NEWS),
    Doc(doc_id="late", kind="news", ticker="ACME", release_ts=datetime(2024, 5, 6, 9),
        text="Released after the decision: must not be seen."),
)
FILING = Doc(doc_id="8k-1", kind="8-K", ticker="ACME", release_ts=datetime(2024, 5, 2, 17),
             text=EIGHT_K, items=("4.02",))

TEST_VALUES = {
    "llm_roles.text_features.enabled": True,
    "llm_roles.text_features.documents": "Item 1A from 10-K only; MD&A from 10-K and 10-Q",
    "llm_roles.text_features.fields": {
        "tone_change": {"type": "number", "min": -1, "max": 1},
        "control_issue": {"type": "enum", "values": ["yes", "no"]},
    },
    "llm_roles.text_features.change_method": "sentence_diff",
    "llm_roles.text_features.max_input_tokens": 100_000,
    "llm_roles.text_features.action_map": {"control_issue": {"yes": "flag", "no": "none"}},
    "llm_roles.alert_explainer.enabled": True,
    "graph.gate.signal": "test_alert",
    "llm_roles.alert_explainer.answer_enum": "fundamental | one_off | market_wide | unclear",
    "llm_roles.alert_explainer.action_map": {"fundamental": "A", "one_off": "B",
                                             "market_wide": "C", "unclear": "D"},
    "llm_roles.alert_explainer.documents": "8-K and news",
    "llm_roles.alert_explainer.lookback_days": 5,
    "llm_roles.alert_explainer.max_input_chars": 5000,
    "llm_roles.event_classifier.enabled": True,
    "llm_roles.event_classifier.filing_items": ["4.02", "2.06", "going-concern language"],
    "llm_roles.event_classifier.going_concern_phrases": {
        "same_sentence": ["substantial doubt", "going concern"]},
    "llm_roles.event_classifier.going_concern_excerpt":
        "paragraph containing the matched sentence, plus its section header",
    "llm_roles.event_classifier.missing_header_label": "Section unknown",
    "llm_roles.event_classifier.answer_enum": ["restatement", "other"],
    "llm_roles.event_classifier.action_map": {"restatement": "X", "other": "Y"},
    "llm_roles.event_classifier.max_input_tokens": 100_000,
    "llm_roles.event_classifier.excerpt_label": "<form> filed <YYYY-MM-DD>: going-concern language",
    "graph.llm_node_position": {"text_features": "pre_cases", "alert_explainer": "pre_risk",
                                "event_classifier": "pre_risk"},
}

REPLIES = {
    "what changed": {"tone_change": -0.5, "control_issue": "yes",
                     "evidence": ["We identified a material weakness in internal control."]},
    "risk alert": {"answer": "one_off", "evidence": ["a product recall"]},
    "which class": {"answer": "restatement",
                    "evidence": ["Non-Reliance on Previously Issued Financial Statements"]},
}


class CountingTable:
    """Token counts for any prompt: one token per 4 characters, the served models offset by
    their position (the last model counts the most)."""

    def __init__(self, extra: int = 0) -> None:
        self.extra = extra

    @property
    def models(self) -> tuple[str, ...]:
        return served_models()

    def counts(self, messages):  # noqa: ANN001, ANN201
        n = sum(len(m["content"]) for m in messages) // 4
        return {m: n + i * self.extra for i, m in enumerate(self.models)}


TOKENS = CountingTable()


class FakeLLM:
    """Returns fixed JSON chosen by the node's system prompt; records every prompt."""

    model = "fake/model"

    def __init__(self, replies: dict[str, object] | None = None) -> None:
        self.replies = REPLIES if replies is None else replies
        self.seen: list[list[dict[str, str]]] = []

    def count_prompt_tokens(self, messages):  # noqa: ANN001, ANN201
        """A stand-in tokenizer: one token per 4 characters of the prompt."""
        return sum(len(m["content"]) for m in messages) // 4

    def complete(self, messages):  # noqa: ANN001, ANN201
        self.seen.append(messages)
        for marker, reply in self.replies.items():
            if marker in messages[0]["content"]:
                text = reply if isinstance(reply, str) else json.dumps(reply)
                return Completion(text=text, input_tokens=1, output_tokens=1,
                                  finish_reason="stop")
        raise AssertionError("no fake reply for this prompt")


@pytest.fixture
def approved(register):  # noqa: ANN001, ANN201
    register.set(TEST_VALUES)
    return register


def _event(**extra: object) -> dict:
    return {"ticker": "ACME", "asof": ASOF, "docs": DOCS, "filing": FILING,
            "signals_fired": ("test_alert",), **SENTINELS, **extra}


def _build(llm: FakeLLM, log: list) -> LLMNodes:
    kw = {"asof_col": "asof", "record": log.append, "tokens": TOKENS}
    return LLMNodes(text_features=build_text_features(llm, **kw),
                    alert_explainer=build_alert_explainer(llm, **kw),
                    event_classifier=build_event_classifier(llm, **kw))


def _case(side: str) -> Case:
    return Case(side=side, score=0.5,
                evidence=(Evidence(name="x", value=1.0, z=0.5, weight=1.0, asof=ASOF),))


def _quant(seen: dict) -> EventNodes:
    def pm(e, b, r, rules):  # noqa: ANN001, ANN202
        return PMDecision(direction="long", net=0.1, requested_size=0.05, reason="test")

    def risk(e, d, rules):  # noqa: ANN001, ANN202
        seen["llm"] = e[RISK_LLM_KEY]
        return d.requested_size, None
    return EventNodes(gate=lambda e: (True, "alert"), bull=lambda e: _case("bull"),
                      bear=lambda e: _case("bear"), pm=pm, risk=risk, audit=lambda e: 1.0)


# --- build time: pending keys raise ------------------------------------------------------------


@pytest.mark.parametrize("build", [build_text_features, build_event_classifier])
def test_node_builds_from_the_shipped_register(build) -> None:  # noqa: ANN001
    """Every text_features and event_classifier key is approved (token limit 31,488 since
    2026-12-08): the nodes build from the shipped register."""
    assert build(FakeLLM(), asof_col="asof", record=lambda r: None, tokens=TOKENS) is not None


def test_token_counts_must_cover_every_served_model(approved) -> None:  # noqa: ANN001
    partial = TokenTable(table={}, models=served_models()[:1])
    with pytest.raises(ValueError, match="every served model"):
        build_text_features(FakeLLM(), asof_col="asof", record=lambda r: None, tokens=partial)


@pytest.mark.parametrize("build", [build_alert_explainer])
def test_each_node_raises_while_its_keys_are_pending(build) -> None:  # noqa: ANN001
    with pytest.raises(decisions.DecisionPending):
        build(FakeLLM(), asof_col="asof", record=lambda r: None, tokens=TOKENS)


@pytest.mark.parametrize("key", [k for k in TEST_VALUES if k.startswith("llm_roles.")]
                         + ["graph.gate.signal", "llm_roles.text_features.skip_without_prior_year"])
def test_any_single_pending_key_blocks_its_node(approved, key: str) -> None:  # noqa: ANN001
    approved.make_pending(key)
    node = "alert_explainer" if key == "graph.gate.signal" else key.split(".")[1]
    build = {"text_features": build_text_features, "alert_explainer": build_alert_explainer,
             "event_classifier": build_event_classifier}[node]
    with pytest.raises(decisions.DecisionPending):
        build(FakeLLM(), asof_col="asof", record=lambda r: None, tokens=TOKENS)


def test_node_position_pending_blocks_the_graph(approved) -> None:  # noqa: ANN001
    approved.make_pending("graph.llm_node_position")
    with pytest.raises(decisions.DecisionPending):
        run_event(_quant({}), Rules(), _event(), _build(FakeLLM(), []))


def test_score_only_logs_features_without_action(approved) -> None:  # noqa: ANN001
    approved.set({"llm_roles.text_features.action_map": "score_only"})
    log: list = []
    res = build_text_features(FakeLLM(), asof_col="asof", record=log.append,
                              tokens=TOKENS)(_event())
    assert res["valid"] and res["answer"]["control_issue"] == "yes" and res["action"] is None


def test_node_without_a_position_is_pending(approved) -> None:  # noqa: ANN001
    approved.set({"graph.llm_node_position": {"text_features": "pre_cases"}})
    with pytest.raises(decisions.DecisionPending, match="has no entry"):
        run_event(_quant({}), Rules(), _event(), _build(FakeLLM(), []))


def test_disabled_node_is_not_built(approved) -> None:  # noqa: ANN001
    approved.set({"llm_roles.alert_explainer.enabled": False})
    assert build_alert_explainer(FakeLLM(), asof_col="asof", record=lambda r: None,
                                 tokens=TOKENS) is None


# --- wiring -------------------------------------------------------------------------------------


def test_graph_order_gate_cases_pm_risk_audit(approved) -> None:  # noqa: ANN001
    seen: dict = {}
    llm, log = FakeLLM(), []
    out = run_event(_quant(seen), Rules(), _event(), _build(llm, log))
    t = out["trace"]
    assert t[0] == "gate" and t[-2:] == ["risk", "audit"]
    assert t.index("text_features") < min(t.index("bull"), t.index("bear"))
    assert max(t.index("bull"), t.index("bear")) < t.index("pm")
    assert t.index("pm") < t.index("alert_explainer") < t.index("event_classifier")
    assert t.index("event_classifier") < t.index("risk")
    assert [r["node"] for r in seen["llm"]] == ["text_features", "alert_explainer",
                                                "event_classifier"]
    assert [r["action"] for r in seen["llm"]] == [{"control_issue": "flag"}, "B", "X"]
    assert out["final_size"] == pytest.approx(0.05) and len(llm.seen) == 3 and len(log) == 3


def test_graph_order_all_pre_cases(approved) -> None:  # noqa: ANN001
    approved.set({"graph.llm_node_position": dict.fromkeys(
        ("text_features", "alert_explainer", "event_classifier"), "pre_cases")})
    t = run_event(_quant({}), Rules(), _event(), _build(FakeLLM(), []))["trace"]
    assert t[:4] == ["gate", "text_features", "alert_explainer", "event_classifier"]
    assert t[-3:] == ["pm", "risk", "audit"]


def test_gate_fail_runs_no_llm_node(approved) -> None:  # noqa: ANN001
    nodes = _quant({})
    closed = EventNodes(gate=lambda e: (False, "calm"), bull=nodes.bull, bear=nodes.bear,
                        pm=nodes.pm, risk=nodes.risk, audit=nodes.audit)
    llm = FakeLLM()
    out = run_event(closed, Rules(), _event(), _build(llm, []))
    assert out["trace"] == ["gate", "no_trade"] and llm.seen == []


def test_quant_graph_unchanged_without_llm_nodes() -> None:
    out = run_event(_quant({}), Rules(), _event())
    assert out["trace"][0] == "gate" and out["trace"][-3:] == ["pm", "risk", "audit"]
    assert out["llm_results"] == []


# --- skips --------------------------------------------------------------------------------------


def test_alert_explainer_runs_only_when_its_signal_fired(approved) -> None:  # noqa: ANN001
    llm, log = FakeLLM(), []
    node = build_alert_explainer(llm, asof_col="asof", record=log.append, tokens=TOKENS)
    res = node(_event(signals_fired=("other_signal",)))
    assert not res["ran"] and res["skip_reason"] == "gate_signal_not_fired" and llm.seen == []
    assert node(_event())["ran"] and len(llm.seen) == 1


def test_event_classifier_runs_only_on_listed_items(approved) -> None:  # noqa: ANN001
    llm = FakeLLM()
    node = build_event_classifier(llm, asof_col="asof", record=lambda r: None, tokens=TOKENS)
    other = FILING.model_copy(update={"items": ("8.01",)})
    assert node(_event(filing=other))["skip_reason"] == "no_listed_item" and llm.seen == []
    assert node(_event())["answer"]["answer"] == "restatement"


def test_filing_items() -> None:
    assert filing_items("4.02, 2.06, 4.01, 2.05") == ({"4.02", "2.06", "4.01", "2.05"}, False)
    items, gc = filing_items(["4.02", "2.06", "4.01", "2.05", "going-concern language"])
    assert items == {"4.02", "2.06", "4.01", "2.05"} and gc
    with pytest.raises(ValueError):
        filing_items("add going-concern and dividend-cut text")


def test_event_classifier_going_concern_phrase_in_10q(approved) -> None:  # noqa: ANN001
    llm = FakeLLM({"which class": {"answer": "other", "evidence": ["substantial doubt about"]}})
    node = build_event_classifier(llm, asof_col="asof", record=lambda r: None, tokens=TOKENS)
    q = DOCS[1].model_copy(update={"text": "Item 1. Financial Statements\n\nSales rose.\n\n"
                                           "Note 2. Liquidity\n\nThere is substantial doubt "
                                           "about our ability to continue as a going concern."
                                           " We plan to raise capital.\n\nOther text."})
    res = node(_event(filing=q))
    assert res["ran"] and res["action"] == "Y"
    shown = llm.seen[0][1]["content"]
    # the full matched paragraph under its Item heading; nothing else
    assert "Item 1. Financial Statements" in shown and "We plan to raise capital." in shown
    assert "Sales rose" not in shown and "Other text" not in shown
    plain = DOCS[1]  # no phrase: not run
    assert node(_event(filing=plain))["skip_reason"] == "no_listed_item"
    apart = DOCS[1].model_copy(
        update={"text": "There is substantial doubt. It is a going concern."})
    # the two phrases in different sentences: not run
    assert node(_event(filing=apart))["skip_reason"] == "no_listed_item"


# --- no price data in single-name prompts --------------------------------------------------------


def test_no_market_data_reaches_any_single_name_prompt(approved) -> None:  # noqa: ANN001
    llm = FakeLLM()
    run_event(_quant({}), Rules(), _event(), _build(llm, []))
    assert len(llm.seen) == 3
    for messages in llm.seen:
        text = " ".join(m["content"] for m in messages)
        for name, value in SENTINELS.items():
            assert str(value) not in text, f"{name} reached a prompt"
            assert f"{value:g}" not in text, f"{name} reached a prompt"


@pytest.mark.parametrize("field", ["price", "close_price", "ret20", "returns_1d", "vol20",
                                   "rv_20", "volatility", "vix", "vix_4w", "implied_move"])
def test_market_data_field_is_refused(field: str) -> None:
    with pytest.raises(MarketDataInPromptError):
        check_text_only({"ticker": "ACME", field: "1.0"})


@pytest.mark.parametrize("name", ["llm_text_features.md", "llm_alert_explainer.md",
                                  "llm_event_classifier.md"])
def test_templates_have_no_market_data_fields(name: str) -> None:
    tpl = Template.load(PROMPTS / name)
    import re
    fields = set(re.findall(r"<<(\w+)>>", tpl.system + tpl.user))
    check_text_only(dict.fromkeys(fields, "x"))
    assert "documents" in fields


# --- schemas and the evidence validator ----------------------------------------------------------


def test_enum_schema() -> None:
    s = enum_schema("T", ("a", "b"))
    assert s.model_validate({"answer": "a", "evidence": ["q"]}).answer == "a"
    for bad in ({"answer": "c", "evidence": ["q"]}, {"answer": "a", "evidence": []},
                {"answer": "a"}, {"answer": "a", "evidence": ["q"], "size": 0.5}):
        with pytest.raises(ValueError):
            s.model_validate(bad)


def test_features_schema() -> None:
    s = features_schema(TEST_VALUES["llm_roles.text_features.fields"])
    ok = s.model_validate({"tone_change": 0.2, "control_issue": "no", "evidence": ["q"]})
    assert ok.tone_change == 0.2
    for bad in ({"tone_change": 2.0, "control_issue": "no", "evidence": ["q"]},
                {"tone_change": 0.2, "control_issue": "maybe", "evidence": ["q"]}):
        with pytest.raises(ValueError):
            s.model_validate(bad)
    with pytest.raises(ValueError):
        features_schema({"evidence": {"type": "number"}})
    with pytest.raises(ValueError):
        features_schema({"x": {"type": "text"}})


def test_evidence_quotes_must_appear_in_input() -> None:
    s = enum_schema("T", ("a", "b"))
    src = "The board approved a buyback."
    assert missing_quotes(["approved a buyback"], src) == []
    assert missing_quotes(["approved a dividend", " "], src) == ["approved a dividend", " "]
    ans, why = parse_answer('{"answer": "a", "evidence": ["approved a buyback"]}', s, src)
    assert ans is not None and why is None
    ans, why = parse_answer('```json\n{"answer": "a", "evidence": ["made up"]}\n```', s, src)
    assert ans is None and why.startswith("quote_not_in_input")
    assert parse_answer("cut it", s, src) == (None, "not_json")


LOOSE = QuoteRule("letters_digits_ellipsis", 20)


def test_quote_rule_letters_digits_and_ellipsis() -> None:
    src = ("The well-known Company said: “demand was weak.” Revenue fell in the fourth "
           "quarter of fiscal 2024. Refer to Note 8 for details on the restructuring plan.")
    wf, ld = QuoteRule("word_for_word"), QuoteRule("letters_digits")
    q_typo = "well‑known Company said: \"demand  was weak.\""
    assert missing_quotes([q_typo], src, wf) == [q_typo]
    assert missing_quotes([q_typo], src, ld) == []
    assert missing_quotes(["Refer to Note 10"], src, LOOSE) == ["Refer to Note 10"]  # word changed
    assert missing_quotes(["ell-known company"], src, LOOSE) == ["ell-known company"]  # part word
    joined = "Revenue fell in the fourth quarter ... Note 8 for details on the restructuring"
    assert missing_quotes([joined], src, ld) == [joined]
    assert missing_quotes([joined], src, LOOSE) == []
    assert missing_quotes(["Note 8 for details on the restructuring ... Revenue fell in the "
                           "fourth quarter"], src, LOOSE) != []                    # order
    assert missing_quotes(["Revenue fell ... restructuring plan"], src, LOOSE) != []  # < 20
    assert missing_quotes(["demand was weak…"], src, LOOSE) == []           # one piece


def test_answer_parsing_rules() -> None:
    s = features_schema({"g": {"type": "enum", "values": [-1, 0, 1]}, "b": {"type": "bool"}})
    src = "The board approved a buyback."
    ok = '{"g": "0", "b": "false", "evidence": ["approved a buyback"]}'
    kw = {"quote_rule": QuoteRule("word_for_word")}
    assert parse_answer(ok, s, src, parsing="strict", **kw)[1].startswith("schema")
    ans, why = parse_answer(ok, s, src, parsing="text_values", **kw)
    assert why is None and ans.g == 0 and ans.b is False
    for bad in ('"+1"', '" 0"', '"2"', "true", "false", "0.0", "1.0"):
        assert parse_answer(ok.replace('"0"', bad), s, src, parsing="text_values",
                            **kw)[1].startswith("schema")
    assert parse_answer(ok.replace('"false"', '"False"'), s, src, parsing="text_values",
                        **kw)[1].startswith("schema")
    plain = '{"g": -1, "b": false, "evidence": ["approved a buyback"]}'
    for p in ("strict", "text_values"):  # a JSON integer passes under every rule
        assert parse_answer(plain, s, src, parsing=p, **kw)[0].g == -1
    assert parse_answer(ok.replace('"0"', "1"), s, src, parsing="text_values", **kw)[0].g == 1
    wrapped = f"Here is the JSON object:\n\n```\n{ok}\n```"
    assert parse_answer(wrapped, s, src, parsing="text_values", **kw) == (None, "not_json")
    assert parse_answer(wrapped, s, src, parsing="text_values_and_extract", **kw)[1] is None
    assert parse_answer(f"{ok}\n{ok}", s, src, parsing="text_values_and_extract",
                        **kw) == (None, "several_json_objects")
    cut = '{"g": 0, "b": false, "evidence": ["approved a buyback"], "x": {"y": 1}, "z": '
    assert parse_answer(cut, s, src, parsing="text_values_and_extract", **kw) == (None, "not_json")
    assert parse_answer("no json", s, src, parsing="text_values_and_extract",
                        **kw) == (None, "not_json")


def test_invalid_answer_has_no_action_and_is_recorded(approved) -> None:  # noqa: ANN001
    log: list = []
    llm = FakeLLM({"risk alert": {"answer": "one_off", "evidence": ["not in the text"]}})
    res = build_alert_explainer(llm, asof_col="asof", record=log.append, tokens=TOKENS)(_event())
    assert res["ran"] and not res["valid"] and res["action"] is None
    assert log == [res] and res["prompt_hash"] and res["raw"]


# --- actions ------------------------------------------------------------------------------------


def test_actions_come_from_the_register(approved) -> None:  # noqa: ANN001
    a = enum_schema("A", ("fundamental", "one_off", "market_wide", "unclear"))
    assert alert_action(a(answer="market_wide", evidence=["q"])) == "C"
    c = enum_schema("C", ("restatement", "other"))
    assert classifier_action(c(answer="other", evidence=["q"])) == "Y"
    approved.set({"llm_roles.event_classifier.action_map": {"restatement": "X"}})
    with pytest.raises(ActionMapError):
        classifier_action(c(answer="other", evidence=["q"]))
    approved.make_pending("llm_roles.alert_explainer.action_map")
    with pytest.raises(decisions.DecisionPending):
        alert_action(a(answer="unclear", evidence=["q"]))


# --- inputs: change vs prior-year filing, point in time, sealed year -----------------------------


def test_sentence_diff() -> None:
    added, removed = sentence_diff(CUR_10Q, PRIOR_10Q)
    assert "material weakness" in added and "new CFO" in added
    assert "will retire" in removed and "Revenue grew" not in added + removed


DOCS_RULE = "Item 1A from 10-K only; MD&A from 10-K and 10-Q"


def _tf_input(docs=DOCS, asof=ASOF, method="sentence_diff"):  # noqa: ANN001, ANN202
    return text_features_input(docs, "ACME", asof, documents=DOCS_RULE, change_method=method,
                               sealed=2025, near_duplicate=(NEAR_DUP_MEASURE, 0.9))


def test_text_features_input_sections_and_pointer() -> None:
    inp, why = _tf_input()
    assert why is None
    labels = [label for label, _ in inp.sections]
    assert labels == [
        "MD&A, 10-Q filed 2024-05-01 vs 10-Q filed 2023-05-02 (1y earlier): sentences added",
        "MD&A, 10-Q filed 2024-05-01 vs 10-Q filed 2023-05-02 (1y earlier): sentences removed"]
    assert "Not shown for a 10-Q" not in inp.text()  # Item 1A comes from 10-Ks only
    assert "after the decision" not in " ".join(
        d.text for d in point_in_time(DOCS, "ACME", ASOF, 2025))


def test_text_features_skips_are_counted_never_filled() -> None:
    early, why = _tf_input(asof=datetime(2024, 4, 1))  # 2024 10-Q not public; 2023 has no pair
    assert early is None and why == "missing_prior_year_filing"
    no_mdna = DOCS[1].model_copy(update={"sections": {}})
    assert _tf_input(docs=(DOCS[0], no_mdna))[1] == "section_missing"


def test_ten_k_shows_item_1a_and_mdna() -> None:
    prior = Doc(doc_id="k1", kind="10-K", ticker="ACME", release_ts=datetime(2023, 2, 1),
                text="", sections={"risk_factors": "Old risk.", "mdna": "Old mdna."})
    cur = Doc(doc_id="k2", kind="10-K", ticker="ACME", release_ts=datetime(2024, 2, 1), text="",
              sections={"risk_factors": "New risk.", "mdna": "New mdna."}, prior_doc_id="k1",
              pair_gap="1y")
    inp, _ = _tf_input(docs=(prior, cur))
    heads = [label.split(",")[0] for label, _ in inp.sections]
    assert heads == ["Item 1A Risk Factors"] * 2 + ["MD&A"] * 2


def test_sealed_year_is_refused() -> None:
    sealed_doc = DOCS[0].model_copy(update={"release_ts": datetime(2025, 3, 1)})
    with pytest.raises(SealedYearError):
        point_in_time([sealed_doc], "ACME", ASOF, 2025)
    with pytest.raises(SealedYearError):
        point_in_time(DOCS, "ACME", datetime(2025, 6, 1), 2025)


def test_feature_table_for_ic(approved) -> None:  # noqa: ANN001
    log: list = []
    build_text_features(FakeLLM(), asof_col="asof", record=log.append, tokens=TOKENS)(_event())
    tbl = feature_table(log)
    assert tbl.columns == ["date", "ticker", "tone_change", "control_issue"]
    assert tbl.row(0) == (ASOF.date(), "ACME", -0.5, "yes")


def test_register_fields_format_bool_and_int_enum(register) -> None:  # noqa: ANN001
    """The fields Nile approved 2026-12-07, as stored in the shipped register."""
    import yaml

    from tests.conftest import SHIPPED_REGISTER
    fields = yaml.safe_load(SHIPPED_REGISTER.read_text(encoding="utf-8"))[
        "llm_roles"]["text_features"]["fields"]["value"]
    s = features_schema(fields)
    ok = s.model_validate({"guidance_change": -1, "new_risk_factor": True,
                           "impairment_or_restructuring": False, "going_concern": False,
                           "customer_concentration_change": 0, "tone_change": 1,
                           "evidence": ["q"]})
    assert ok.guidance_change == -1 and ok.new_risk_factor is True
    for bad in ({"guidance_change": 2}, {"new_risk_factor": "yes"}, {"tone_change": "1"}):
        with pytest.raises(ValueError):
            s.model_validate({**ok.model_dump(), **bad})


def test_log_only_node_runs_outside_the_book_path(approved) -> None:  # noqa: ANN001
    """event_classifier at log_only: it runs even when the gate is closed and the Risk Manager
    never sees its answer (Nile 2026-12-07)."""
    approved.set({"graph.llm_node_position": {"text_features": "pre_cases",
                                               "alert_explainer": "pre_risk",
                                               "event_classifier": "log_only"}})
    seen: dict = {}
    llm = FakeLLM()
    out = run_event(_quant(seen), Rules(), _event(), _build(llm, []))
    assert "event_classifier" in out["trace"]
    assert [r["node"] for r in seen["llm"]] == ["text_features", "alert_explainer"]
    nodes = _quant({})
    closed = EventNodes(gate=lambda e: (False, "calm"), bull=nodes.bull, bear=nodes.bear,
                        pm=nodes.pm, risk=nodes.risk, audit=nodes.audit)
    out = run_event(closed, Rules(), _event(), _build(FakeLLM(), []))
    assert "event_classifier" in out["trace"] and "no_trade" in out["trace"]


def test_score_only_path_logs_and_passes_through(approved) -> None:  # noqa: ANN001
    from tc.agents.score_only import score_only_nodes
    approved.set({"llm_roles.text_features.action_map": "score_only",
                  "graph.llm_node_position": {"text_features": "pre_cases"}})
    log: list = []
    llm = LLMNodes(text_features=build_text_features(FakeLLM(), asof_col="asof",
                                                     record=log.append, tokens=TOKENS))
    out = run_event(score_only_nodes(), Rules(highvol_gate=False), _event(), llm)
    assert out["trace"][0] == "text_features" and out["final_size"] == 0.0
    assert log[0]["valid"] and log[0]["action"] is None


def test_classifier_paragraph_header_is_last_item_heading() -> None:
    rule = {"same_sentence": ["substantial doubt", "going concern"]}
    text = ("PART I\n\nItem 1A. Risk Factors\n\nRisks.\n\nPART II - ITEM 7. Management's "
            "Discussion\n\nLiquidity.\n\nSubstantial doubt exists about our going concern.")
    assert phrase_paragraphs(text, rule) == [
        ("PART II - ITEM 7. Management's Discussion",
         "Substantial doubt exists about our going concern.")]
    assert phrase_paragraphs("Substantial doubt about the going concern.", rule) == [
        (None, "Substantial doubt about the going concern.")]


def test_classifier_missing_header_is_kept_and_flagged(approved) -> None:  # noqa: ANN001
    """No Item heading: shown under "Section unknown", run, flagged (Nile 2026-12-07)."""
    llm = FakeLLM({"which class": {"answer": "other", "evidence": ["substantial doubt about"]}})
    log: list = []
    node = build_event_classifier(llm, asof_col="asof", record=log.append, tokens=TOKENS)
    bare = DOCS[1].model_copy(update={"text": "There is substantial doubt about our ability "
                                              "to continue as a going concern."})
    res = node(_event(filing=bare))
    assert res["ran"] and res["flags"] == ["section_header_missing"]
    assert "Section unknown\n\nThere is substantial doubt" in llm.seen[0][1]["content"]


def test_classifier_identical_paragraphs_shown_once() -> None:
    rule = {"same_sentence": ["substantial doubt", "going concern"]}
    p = "Substantial doubt exists about our going concern."
    text = f"Item 1A. Risk Factors\n\n{p}\n\nItem 8. Financial Statements\n\n{p}"
    assert phrase_paragraphs(text, rule) == [("Item 1A. Risk Factors", p)]


def test_no_character_limit_remains(approved) -> None:  # noqa: ANN001
    """max_input_chars is retired (Nile 2026-12-08): a long input runs when its prompt is
    within the token limit."""
    llm = FakeLLM()
    node = build_event_classifier(llm, asof_col="asof", record=lambda r: None, tokens=TOKENS)
    long_8k = FILING.model_copy(update={"text": EIGHT_K + " x" * 70000})
    assert node(_event(filing=long_8k))["ran"]


# --- token limit (item 30, Nile 2026-12-08) ------------------------------------------------


def test_prompt_over_the_token_limit_is_skipped_before_sending(approved) -> None:  # noqa: ANN001
    """The rendered prompt's highest count over the served models decides; over the limit:
    skipped, counted as over_limit, never sent and never cut."""
    llm = FakeLLM()
    records: list[dict] = []
    approved.set({"llm_roles.event_classifier.max_input_tokens": 10})
    node = build_event_classifier(llm, asof_col="asof", record=records.append, tokens=TOKENS)
    res = node(_event())
    assert res["skip_reason"] == "over_limit" and not res["ran"] and llm.seen == []
    assert res["prompt_tokens_max"] > 10 and res["max_input_tokens"] == 10
    assert set(res["prompt_tokens"]) == set(served_models())
    assert records == [res]


def test_the_highest_count_over_the_models_decides_for_every_model(approved) -> None:  # noqa: ANN001
    """One model over the limit skips the event on every model (Nile 2026-12-08, item 36)."""
    llm = FakeLLM()
    base = TOKENS.counts(  # counts of the prompt the node will render
        [{"role": "system", "content": ""}, {"role": "user", "content": ""}])
    assert base  # every served model counted
    res0 = build_event_classifier(llm, asof_col="asof", record=lambda r: None,
                                  tokens=TOKENS)(_event())
    n = res0["prompt_tokens_max"]
    approved.set({"llm_roles.event_classifier.max_input_tokens": n + 5})
    over = CountingTable(extra=10)  # the last served model counts n + 10 * (models - 1)
    res = build_event_classifier(FakeLLM(), asof_col="asof", record=lambda r: None,
                                 tokens=over)(_event())
    assert not res["ran"] and res["skip_reason"] == "over_limit"
    assert res["prompt_tokens_max_model"] == served_models()[-1]


def test_prompt_within_the_token_limit_runs_and_records_both_counts(approved) -> None:  # noqa: ANN001
    llm = FakeLLM()
    res = build_event_classifier(llm, asof_col="asof", record=lambda r: None,
                                 tokens=TOKENS)(_event())
    assert res["ran"] and res["prompt_tokens_server"] == llm.count_prompt_tokens(llm.seen[0])
    assert res["prompt_tokens_max"] == max(TOKENS.counts(llm.seen[0]).values())
    assert "model_version" in res


def test_an_uncounted_prompt_stops_the_run(approved) -> None:  # noqa: ANN001
    stale = TokenTable(table={}, models=served_models())
    node = build_event_classifier(FakeLLM(), asof_col="asof", record=lambda r: None,
                                  tokens=stale)
    with pytest.raises(PromptNotCountedError):
        node(_event())


# --- cleaned sentence diff (item 35, Nile 2026-12-08) --------------------------------------


def test_cleaned_diff_drops_moved_reformatted_and_number_tables() -> None:
    prior = ("Alpha is first. Beta comes second. Our  products are sold widely. "
             "| | 2023 | 2022 | | Sales | 1,200 | 1,100 | We rely on suppliers.")
    cur = ("Beta comes second. Alpha is first. Our products are sold widely. "
           "| | 2024 | 2023 | | Sales | 1,300 | 1,200 | We rely on suppliers.")
    assert cleaned_sentence_diff(cur, prior, threshold=0.9) == ([], [], [])


def test_cleaned_diff_keeps_bullet_prose_and_number_only_changes() -> None:
    prior = "Revenue was $5.0 billion in 2023. Other text stays."
    cur = ("Revenue was $6.1 billion in 2024. Other text stays. "
           "| | • | We may be unable to hire staff in key markets.")
    added, removed, edited = cleaned_sentence_diff(cur, prior, threshold=0.9)
    assert added == ["Revenue was $6.1 billion in 2024.",
                     "We may be unable to hire staff in key markets."]
    assert removed == ["Revenue was $5.0 billion in 2023."] and edited == []
    assert number_table_span("| | • | some prose here") == (0, 7)  # bullet marker only
    assert number_table_span("| Sales | grew strongly | in Asia |") is None  # text cells


def test_cleaned_diff_collapses_near_duplicates_into_edited_lines() -> None:
    prior = "We face competition from many companies in our markets. A risk ended."
    cur = "We face intense competition from many companies in our markets. A new risk emerged."
    added, removed, edited = cleaned_sentence_diff(cur, prior, threshold=0.9)
    assert edited == ['edited: We face intense competition from many companies in our markets. '
                      '(changed: "" -> "intense")']
    assert added == ["A new risk emerged."] and removed == ["A risk ended."]
    assert cleaned_sentence_diff(cur, prior, threshold=0.99)[2] == []  # below the threshold


def test_text_features_input_with_the_cleaned_diff_has_an_edited_block() -> None:
    inp, why = _tf_input(method="cleaned_sentence_diff")
    assert why is None
    assert [label.rsplit(": ", 1)[1] for label, _ in inp.sections] == [
        "sentences added", "sentences removed", "sentences edited"]


# --- excerpt label from the register (item 23, Nile 2026-12-08) ----------------------------


def test_going_concern_excerpt_label_is_read_from_the_register(approved) -> None:  # noqa: ANN001
    q = DOCS[1].model_copy(update={"text": "Item 7. MD&A\n\nThere is substantial doubt about our "
                                           "ability to continue as a going concern."})
    llm = FakeLLM({"which class": {"answer": "other", "evidence": ["substantial doubt about"]}})
    build_event_classifier(llm, asof_col="asof", record=lambda r: None,
                           tokens=TOKENS)(_event(filing=q))
    assert f"[10-Q filed {q.release_ts:%Y-%m-%d}: going-concern language (1 of 1)]" in \
        llm.seen[0][1]["content"]
    approved.set({"llm_roles.event_classifier.excerpt_label": "<form>: going-concern language"})
    llm2 = FakeLLM({"which class": {"answer": "other", "evidence": ["substantial doubt about"]}})
    build_event_classifier(llm2, asof_col="asof", record=lambda r: None,
                           tokens=TOKENS)(_event(filing=q))
    assert "[10-Q: going-concern language (1 of 1)]" in llm2.seen[0][1]["content"]
