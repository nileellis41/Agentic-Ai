"""LLM role v2: three LLM nodes inside the agents v2 graph (docs/agents_v2.md, "LLM role v2").

The LLM answers one narrow question about text per call and returns a fixed schema. It never
sets size, weight, timing or direction: a pure action function maps its answer to an action
only through the decision register (config/decisions.yaml).

    text_features     10-K/10-Q change vs the prior-year filing (+ call transcript) -> fields
    alert_explainer   only after the graph's gate signal (graph.gate.signal) fired -> one enum value
    event_classifier  only on 8-Ks with the register's items, or 10-K/10-Qs with going-concern
                      language (phrase match) -> one enum value

Each node has a fixed input builder, a fixed prompt template (docs/prompts/llm_*.md), a pydantic
output schema with an evidence field, a validator that checks every quote appears in the input,
and a pure action function. Every value the node needs is read from the register when the node
is built, so a node raises `decisions.DecisionPending` at build time while a key is pending.

Single-name prompts are text only: the builders read documents, never the event's numeric
columns, and `check_text_only` refuses any prompt field named after market data.
"""

from __future__ import annotations

import difflib
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, create_model

import decisions
from tc.llm.backend import Backend, prompt_hash

PROMPTS = Path(__file__).resolve().parents[3] / "docs" / "prompts"
NODE_NAMES = ("text_features", "alert_explainer", "event_classifier")
POSITIONS = ("pre_cases", "pre_risk", "log_only")

# Event keys the LLM nodes read. Nothing else from the event reaches a prompt.
DOCS_KEY = "docs"              # tuple[Doc, ...]: point-in-time text supplied by the data layer
TICKER_KEY = "ticker"
SIGNALS_KEY = "signals_fired"  # names of the alert signals that fired for this decision
FILING_KEY = "filing"          # the 8-K or 10-K/10-Q Doc behind an event_classifier pass

_FENCE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_ITEM = re.compile(r"^\d+\.\d{2}$")
GOING_CONCERN = "going-concern language"  # filing_items entry: phrase match in 10-K/10-Q text
_TOKEN_SPLIT = re.compile(r"[^a-z]+")

# Field-name tokens that mean market data. A single-name prompt field with any of them is refused.
MARKET_TOKENS = frozenset({
    "price", "prices", "close", "ret", "rets", "return", "returns", "vol", "vols", "volatility",
    "vix", "iv", "implied", "drawdown", "rv",
})

USER_MARK = "=== USER ==="
_FIELD = re.compile(r"<<(\w+)>>")

Recorder = Callable[[dict[str, Any]], None]
NodeFn = Callable[[dict[str, Any]], dict[str, Any]]


class MarketDataInPromptError(RuntimeError):
    """A price, return, volatility or VIX field reached a single-name prompt."""


class SealedYearError(RuntimeError):
    """A document or decision in the sealed year reached an LLM node."""


class ActionMapError(KeyError):
    """The register's action map has no entry for this answer."""


@dataclass(frozen=True)
class Template:
    system: str
    user: str

    @classmethod
    def load(cls, path: Path) -> Template:
        sys_, user = path.read_text(encoding="utf-8").split(USER_MARK)
        return cls(sys_.strip(), user.strip())

    def render(self, fields: dict[str, str]) -> list[dict[str, str]]:
        want = set(_FIELD.findall(self.user)) | set(_FIELD.findall(self.system))
        if want != set(fields):
            raise ValueError(f"prompt fields differ from the template: {want ^ set(fields)}")
        sub = lambda s: _FIELD.sub(lambda m: fields[m.group(1)], s)  # noqa: E731  one pass
        return [{"role": "system", "content": sub(self.system)},
                {"role": "user", "content": sub(self.user)}]


# --- inputs -----------------------------------------------------------------------------------


class Doc(BaseModel):
    """One point-in-time document. `release_ts` is when it became public (ET, naive).
    A 10-K/10-Q carries its extracted `sections` (risk_factors, mdna) and the pointer to its
    comparable filing (`prior_doc_id`, `pair_gap`), from the text_features filing table."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    doc_id: str
    kind: Literal["10-K", "10-Q", "transcript", "8-K", "news"]
    ticker: str
    release_ts: datetime
    text: str
    fiscal_year: int | None = None
    fiscal_quarter: int | None = None
    items: tuple[str, ...] = ()
    sections: dict[str, str] = Field(default_factory=dict)
    prior_doc_id: str | None = None
    pair_gap: str | None = None


class NodeInput(BaseModel):
    """The text a node shows the LLM, as labelled sections. Quotes are checked against it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ticker: str
    asof: datetime
    sections: tuple[tuple[str, str], ...]

    def text(self) -> str:
        return "\n\n".join(f"[{label}]\n{body}" for label, body in self.sections)


def check_text_only(fields: dict[str, str]) -> None:
    """Refuse a prompt field named after market data (prices, returns, volatility, VIX)."""
    bad = sorted(k for k in fields if set(_TOKEN_SPLIT.split(k.lower())) & MARKET_TOKENS)
    if bad:
        raise MarketDataInPromptError(f"market data fields in a single-name prompt: {bad}")


def _sealed() -> int:
    return int(decisions.get("evaluation.sealed_year"))


def point_in_time(docs: Sequence[Doc], ticker: str, asof: datetime, sealed: int) -> list[Doc]:
    """This ticker's documents released before `asof`. A sealed-year date or document raises."""
    if asof.year == sealed:
        raise SealedYearError(f"decision date {asof:%Y-%m-%d} is in the sealed year")
    for d in docs:
        if d.release_ts.year == sealed:
            raise SealedYearError(f"{d.doc_id} was released in the sealed year {sealed}")
    return sorted((d for d in docs if d.ticker == ticker and d.release_ts < asof),
                  key=lambda d: d.release_ts)


def _clip(text: str, chars: int) -> str:
    return text[:chars]


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(" ".join(text.split())) if s.strip()]


def sentence_diff(current: str, prior: str) -> tuple[str, str]:
    """(sentences added in `current`, sentences removed from `prior`), in document order."""
    a, b = sentences(prior), sentences(current)
    added, removed = [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag in ("replace", "delete"):
            removed += a[i1:i2]
        if tag in ("replace", "insert"):
            added += b[j1:j2]
    return "\n".join(added), "\n".join(removed)


def _choice(value: Any) -> str:  # noqa: ANN401
    """Register option strings read 'name: explanation'; the name is the choice."""
    return str(value).split(":", 1)[0].strip()


# llm_roles.text_features.documents -> sections shown per form (Nile 2026-12-07)
FEATURE_DOCS = {
    "Item 1A from 10-K only; MD&A from 10-K and 10-Q": {"10-K": ("risk_factors", "mdna"),
                                                        "10-Q": ("mdna",)},
}
SECTION_LABEL = {"risk_factors": "Item 1A Risk Factors", "mdna": "MD&A"}


def text_features_input(
    docs: Sequence[Doc], ticker: str, asof: datetime, *, documents: str, change_method: str,
    max_chars: int, sealed: int,
) -> tuple[NodeInput | None, str | None]:
    """The latest 10-K/10-Q released before `asof` against its comparable filing (the table's
    prior pointer), per section, as sentences added and removed, under section headers.
    Returns (input, None) or (None, skip reason), each skip counted, nothing filled:
    no_filing, missing_prior_year_filing, section_missing, over_limit (longer than max_chars)."""
    if documents not in FEATURE_DOCS:
        raise ValueError(f"llm_roles.text_features.documents: unknown value {documents!r}")
    if _choice(change_method) != "sentence_diff":
        raise ValueError(f"llm_roles.text_features.change_method: {change_method!r} not built")
    seen = point_in_time(docs, ticker, asof, sealed)
    filings = [d for d in seen if d.kind in ("10-K", "10-Q")]
    if not filings:
        return None, "no_filing"
    cur = filings[-1]
    prior = [d for d in seen if d.doc_id == cur.prior_doc_id] if cur.prior_doc_id else []
    if not prior:
        return None, "missing_prior_year_filing"
    p = prior[0]
    sections: list[tuple[str, str]] = []
    for name in FEATURE_DOCS[documents][cur.kind]:
        if not cur.sections.get(name) or not p.sections.get(name):
            return None, "section_missing"
        added, removed = sentence_diff(cur.sections[name], p.sections[name])
        head = (f"{SECTION_LABEL[name]}, {cur.kind} filed {cur.release_ts:%Y-%m-%d} vs "
                f"{p.kind} filed {p.release_ts:%Y-%m-%d} ({cur.pair_gap} earlier)")
        sections += [(f"{head}: sentences added", added), (f"{head}: sentences removed", removed)]
    inp = NodeInput(ticker=ticker, asof=asof, sections=tuple(sections))
    if len(inp.text()) > max_chars:
        return None, "over_limit"
    return inp, None


ALERT_DOCS = {"8-K and news": ("8-K", "news"), "8-K only": ("8-K",), "news only": ("news",)}


def alert_input(
    docs: Sequence[Doc], ticker: str, asof: datetime, *, documents: str, lookback_days: int,
    max_chars: int, sealed: int,
) -> NodeInput | None:
    """The ticker's 8-Ks and/or news released in the lookback window before `asof`."""
    if documents not in ALERT_DOCS:
        raise ValueError(f"llm_roles.alert_explainer.documents: unknown value {documents!r}")
    kinds = ALERT_DOCS[documents]
    start = asof - timedelta(days=lookback_days)
    sel = [d for d in point_in_time(docs, ticker, asof, sealed)
           if d.kind in kinds and d.release_ts >= start]
    if not sel:
        return None
    return NodeInput(ticker=ticker, asof=asof, sections=tuple(
        (f"{d.kind} released {d.release_ts:%Y-%m-%d %H:%M}", _clip(d.text, max_chars))
        for d in sel))


def filing_items(value: Any) -> tuple[frozenset[str], bool]:  # noqa: ANN401
    """(8-K item codes, going-concern trigger on) from the register's filing items: a list, or a
    comma-separated string, of item codes and optionally 'going-concern language'."""
    raw = value.split(",") if isinstance(value, str) else list(value)
    entries = [str(x).strip() for x in raw if str(x).strip()]
    gc = GOING_CONCERN in entries
    items = frozenset(e for e in entries if e != GOING_CONCERN)
    other = sorted(i for i in items if not _ITEM.match(i))
    if other:
        raise ValueError(f"llm_roles.event_classifier.filing_items: not 8-K item codes {other}")
    return items, gc


EXCERPT = "paragraph containing the matched sentence, plus its section header"

# A 10-K/10-Q section heading line: "Item 7. Management's ...", "PART II - ITEM 1A ...", or a
# table cell "| ITEM 8. | ...". Same item pattern as tc.data.periodic.
_HEADER = re.compile(r"(?im)^[ \t|]*(?:part[ \t]+i{1,3}v?[\s\.\:\-|,]*)?"
                     r"items?[ \t]+\d{1,2}[a-c]?\b.*$")


def gc_match(sentence: str, rule: dict[str, Any]) -> bool:
    """llm_roles.event_classifier.going_concern_phrases: {same_sentence: [phrases]} = every
    phrase in one sentence (case-insensitive)."""
    if set(rule) != {"same_sentence"}:
        raise ValueError(f"going_concern_phrases: unknown rule {rule!r}")
    low = sentence.lower()
    return all(p.lower() in low for p in rule["same_sentence"])


def phrase_paragraphs(text: str, rule: dict[str, Any]) -> list[tuple[str | None, str]]:
    """(section header, paragraph) for each blank-line-separated paragraph with a sentence that
    matches the rule, in order. The header is the last Item heading line before the paragraph
    (None if there is none). A paragraph identical to an earlier match in the same text is left
    out (Nile 2026-12-07: shown once)."""
    out = []
    seen: set[str] = set()
    pos = 0
    for k, chunk in enumerate(re.split(r"(\n\s*\n)", text)):
        start, pos = pos, pos + len(chunk)
        para = chunk.strip()
        if k % 2 or not para or para in seen:
            continue
        if not any(gc_match(x, rule) for x in sentences(para)):
            continue
        seen.add(para)
        heads = [h.group(0).strip(" \t|") for h in _HEADER.finditer(text, 0, start)]
        out.append((heads[-1] if heads else None, para))
    return out


EXCERPT_FORM, EXCERPT_DATE = "<form>", "<YYYY-MM-DD>"


def render_excerpt_label(label: str, filing: Doc) -> str:
    """llm_roles.event_classifier.excerpt_label with the filing's form and filing date."""
    return label.replace(EXCERPT_FORM, filing.kind).replace(
        EXCERPT_DATE, f"{filing.release_ts:%Y-%m-%d}")


def classifier_input(
    filing: Doc | None, ticker: str, asof: datetime, *, items: frozenset[str],
    going_concern: bool, phrases: dict[str, Any] | None, excerpt: str | None,
    missing_header: str | None, max_chars: int, sealed: int, excerpt_label: str | None = None,
) -> tuple[NodeInput | None, str | None, tuple[str, ...]]:
    """The event's filing, if public before `asof` and either an 8-K carrying one of the items,
    or (going-concern trigger on) a 10-K/10-Q with a sentence matching the phrases: then each
    matching paragraph under its section header (llm_roles.event_classifier.missing_header_label
    when no Item heading precedes it: kept, flagged section_header_missing), each excerpt headed
    by llm_roles.event_classifier.excerpt_label (<form> and <YYYY-MM-DD> filled in).
    Returns (input, None, flags) or (None, skip reason, ()): no_listed_item, over_limit (longer
    than max_chars: skipped, never cut, the same rule as text_features)."""
    if filing is None or not point_in_time([filing], ticker, asof, sealed):
        return None, "no_listed_item", ()
    flags: tuple[str, ...] = ()
    if filing.kind == "8-K":
        if not items & set(filing.items):
            return None, "no_listed_item", ()
        inp = NodeInput(ticker=ticker, asof=asof,
                        sections=((f"8-K items {', '.join(filing.items)}", filing.text),))
    elif filing.kind in ("10-K", "10-Q") and going_concern:
        if excerpt != EXCERPT:
            raise ValueError(f"llm_roles.event_classifier.going_concern_excerpt: {excerpt!r}")
        paras = phrase_paragraphs(filing.text, phrases)
        if not paras:
            return None, "no_listed_item", ()
        if any(h is None for h, _ in paras):
            flags = ("section_header_missing",)
        if excerpt_label is None:
            raise ValueError("llm_roles.event_classifier.excerpt_label is needed for a "
                             "going-concern excerpt")
        label = render_excerpt_label(excerpt_label, filing)
        inp = NodeInput(ticker=ticker, asof=asof, sections=tuple(
            (f"{label} ({i} of {len(paras)})", f"{h or missing_header}\n\n{para}")
            for i, (h, para) in enumerate(paras, 1)))
    else:
        return None, "no_listed_item", ()
    if len(inp.text()) > max_chars:
        return None, "over_limit", ()
    return inp, None, flags


# --- schemas and validation ---------------------------------------------------------------------


class Answer(BaseModel):
    """Every LLM answer quotes its evidence from the input."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence: list[str] = Field(min_length=1)


def enum_values(value: Any) -> tuple[str | int, ...]:  # noqa: ANN401
    """An answer set from the register: a list (strings or integers), or one string 'a | b'."""
    raw = value.split("|") if isinstance(value, str) else list(value)
    out = tuple(x if isinstance(x, int) and not isinstance(x, bool) else str(x).strip()
                for x in raw if str(x).strip())
    if not out or len(set(out)) != len(out):
        raise ValueError(f"answer set must be non-empty and unique: {value!r}")
    return out


def enum_schema(name: str, values: tuple[str | int, ...]) -> type[Answer]:
    return create_model(name, __base__=Answer, answer=(Literal[values], ...))


def features_schema(fields: dict[str, dict[str, Any]]) -> type[Answer]:
    """Output fields from llm_roles.text_features.fields: name -> {type: number, min, max},
    {type: enum, values: [...]} (strings or integers) or {type: bool}."""
    if not isinstance(fields, dict) or not fields:
        raise ValueError("llm_roles.text_features.fields must map field names to specs")
    spec: dict[str, Any] = {}
    for name, f in fields.items():
        if name == "evidence":
            raise ValueError("'evidence' is reserved")
        if f.get("type") == "number":
            spec[name] = (float, Field(ge=f.get("min"), le=f.get("max")))
        elif f.get("type") == "enum":
            spec[name] = (Literal[enum_values(f["values"])], ...)
        elif f.get("type") == "bool":
            spec[name] = (StrictBool, ...)
        else:
            raise ValueError(f"field {name}: type must be number, enum or bool, "
                             f"got {f.get('type')!r}")
    return create_model("TextFeatures", __base__=Answer, **spec)


def field_spec_text(fields: dict[str, dict[str, Any]]) -> str:
    lines = []
    for name, f in fields.items():
        if f["type"] == "number":
            lines.append(f"- {name}: a number from {f.get('min')} to {f.get('max')}"
                         + (f". {f['description']}" if f.get("description") else ""))
        elif f["type"] == "bool":
            lines.append(f"- {name}: true or false"
                         + (f". {f['description']}" if f.get("description") else ""))
        else:
            lines.append(f"- {name}: one of {', '.join(str(v) for v in enum_values(f['values']))}"
                         + (f". {f['description']}" if f.get("description") else ""))
    return "\n".join(lines)


def missing_quotes(quotes: Sequence[str], source: str) -> list[str]:
    """Quotes that do not appear word for word in the input (empty quotes count as missing)."""
    return [q for q in quotes if not q.strip() or q not in source]


def parse_answer(text: str, schema: type[Answer], source: str) -> tuple[Answer | None, str | None]:
    """(answer, None) or (None, why). One JSON object; a single ``` fence is allowed."""
    s = text.strip()
    m = _FENCE.match(s)
    if m:
        s = m.group(1).strip()
    try:
        obj = json.loads(s)
    except json.JSONDecodeError:
        return None, "not_json"
    try:
        ans = schema.model_validate(obj)
    except ValidationError as exc:
        return None, f"schema: {exc.errors()[0]['msg']}"
    bad = missing_quotes(ans.evidence, source)
    if bad:
        return None, f"quote_not_in_input: {bad[0][:80]!r}"
    return ans, None


# --- actions (pure: the answer -> the register's action table) ----------------------------------


def map_action(node: str, answer: str) -> Any:  # noqa: ANN401
    table = decisions.get(f"llm_roles.{node}.action_map")
    if not isinstance(table, dict) or answer not in table:
        raise ActionMapError(f"llm_roles.{node}.action_map has no entry for {answer!r}")
    return table[answer]


def alert_action(answer: Answer) -> Any:  # noqa: ANN401
    return map_action("alert_explainer", answer.answer)  # type: ignore[attr-defined]


def classifier_action(answer: Answer) -> Any:  # noqa: ANN401
    return map_action("event_classifier", answer.answer)  # type: ignore[attr-defined]


def text_features_action(answer: Answer) -> dict[str, Any] | None:
    """For each field the action map lists, its entry for the field's value. A field the map
    does not list has no book action (it is still in the feature table for IC scoring). The
    format for numeric fields is an open question (docs/open_questions.md): raises until set."""
    table = decisions.get("llm_roles.text_features.action_map")
    if table == "score_only":  # no portfolio action until it passes; the output is logged only
        return None
    if not isinstance(table, dict):
        raise ValueError("llm_roles.text_features.action_map must map field names to tables")
    out = {}
    for name, value in answer.model_dump(exclude={"evidence"}).items():
        if name not in table:
            continue
        entry = table[name]
        if isinstance(value, float) or not isinstance(entry, dict):
            raise NotImplementedError("action map format for numeric features is not set")
        if value not in entry:
            raise ActionMapError(f"llm_roles.text_features.action_map.{name}: no {value!r}")
        out[name] = entry[value]
    return out


# --- nodes ------------------------------------------------------------------------------------


def _call(
    node: str, backend: Backend, template: Template, inp: NodeInput, extra: dict[str, str],
    schema: type[Answer], action: Callable[[Answer], Any], record: Recorder,
    flags: tuple[str, ...] = (), max_tokens: int | None = None,
) -> dict[str, Any]:
    """`max_tokens` (llm_roles.<node>.max_input_tokens): the rendered prompt is counted in the
    model's own tokenizer before it is sent; over the limit it is skipped and counted as
    over_limit, never cut."""
    fields = {"ticker": inp.ticker, "decision_date": f"{inp.asof:%Y-%m-%d}",
              "documents": inp.text(), **extra}
    check_text_only(fields)
    messages = template.render(fields)
    counted = None
    if max_tokens is not None:
        counted = prompt_tokens(backend, messages)
        if counted > max_tokens:
            res = {"node": node, "ticker": inp.ticker, "asof": inp.asof.isoformat(),
                   "ran": False, "skip_reason": "over_limit", "valid": False, "answer": None,
                   "action": None, "prompt_tokens_counted": counted, "max_input_tokens": max_tokens}
            record(res)
            return res
    out = backend.complete(messages)
    ans, why = parse_answer(out.text, schema, inp.text())
    res = {
        "node": node, "ticker": inp.ticker, "asof": inp.asof.isoformat(), "ran": True,
        "skip_reason": None, "model": backend.model, "prompt_hash": prompt_hash(messages),
        "model_version": out.model_version, "prompt_tokens_counted": counted,
        "raw": out.text, "finish_reason": out.finish_reason, "input_tokens": out.input_tokens,
        "output_tokens": out.output_tokens, "valid": ans is not None, "invalid_reason": why,
        "answer": None if ans is None else ans.model_dump(),
        "action": None if ans is None else action(ans), "flags": list(flags),
    }
    record(res)
    return res


def prompt_tokens(backend: Backend, messages: list[dict[str, str]]) -> int:
    """The prompt's length in the backend model's own tokenizer. A backend that cannot count
    raises: a token limit is never skipped silently."""
    count = getattr(backend, "count_prompt_tokens", None)
    if count is None:
        raise TypeError(f"{type(backend).__name__} cannot count tokens; a token limit "
                        "(llm_roles.<node>.max_input_tokens) needs the model's tokenizer")
    return int(count(messages))


def _skip(node: str, ticker: str, asof: datetime, why: str, record: Recorder) -> dict[str, Any]:
    res = {"node": node, "ticker": ticker, "asof": asof.isoformat(), "ran": False,
           "skip_reason": why, "valid": False, "answer": None, "action": None}
    record(res)
    return res


def _enabled(node: str) -> bool:
    on = decisions.get(f"llm_roles.{node}.enabled")
    if not isinstance(on, bool):
        raise ValueError(f"llm_roles.{node}.enabled must be true or false")
    return on


def build_text_features(backend: Backend, *, asof_col: str, record: Recorder) -> NodeFn | None:
    """None when llm_roles.text_features.enabled is false. Raises DecisionPending while pending."""
    if not _enabled("text_features"):
        return None
    fields = decisions.get("llm_roles.text_features.fields")
    documents = decisions.get("llm_roles.text_features.documents")
    change_method = decisions.get("llm_roles.text_features.change_method")
    max_chars = int(decisions.get("llm_roles.text_features.max_input_chars"))
    max_tokens = int(decisions.get("llm_roles.text_features.max_input_tokens"))
    decisions.get("llm_roles.text_features.action_map")
    if decisions.get("llm_roles.text_features.skip_without_prior_year") is not True:
        raise NotImplementedError("only the approved skip rule is built: no prior-year filing "
                                  "means skip and count as missing")
    sealed = _sealed()
    schema = features_schema(fields)
    template = Template.load(PROMPTS / "llm_text_features.md")
    extra = {"field_spec": field_spec_text(fields),
             "answer_format": json.dumps({**{k: f"<{k}>" for k in fields},
                                          "evidence": ["exact quote", "..."]})}

    def node(event: dict[str, Any]) -> dict[str, Any]:
        ticker, asof = event[TICKER_KEY], event[asof_col]
        inp, why = text_features_input(event.get(DOCS_KEY, ()), ticker, asof,
                                       documents=documents, change_method=change_method,
                                       max_chars=max_chars, sealed=sealed)
        if inp is None:
            return _skip("text_features", ticker, asof, why, record)  # counted as missing
        return _call("text_features", backend, template, inp, extra, schema,
                     text_features_action, record, max_tokens=max_tokens)

    return node


def build_alert_explainer(backend: Backend, *, asof_col: str, record: Recorder) -> NodeFn | None:
    """Runs only when the graph's gate signal (graph.gate.signal: one gate, Nile 2026-12-07) is
    among the event's fired signals."""
    if not _enabled("alert_explainer"):
        return None
    gate_signal = decisions.get("graph.gate.signal")
    values = enum_values(decisions.get("llm_roles.alert_explainer.answer_enum"))
    documents = decisions.get("llm_roles.alert_explainer.documents")
    lookback = int(decisions.get("llm_roles.alert_explainer.lookback_days"))
    max_chars = int(decisions.get("llm_roles.alert_explainer.max_input_chars"))
    decisions.get("llm_roles.alert_explainer.action_map")
    sealed = _sealed()
    schema = enum_schema("AlertAnswer", values)
    template = Template.load(PROMPTS / "llm_alert_explainer.md")
    extra = {"answer_enum": ", ".join(str(v) for v in values)}

    def node(event: dict[str, Any]) -> dict[str, Any]:
        ticker, asof = event[TICKER_KEY], event[asof_col]
        if gate_signal not in tuple(event.get(SIGNALS_KEY, ())):
            return _skip("alert_explainer", ticker, asof, "gate_signal_not_fired", record)
        inp = alert_input(event.get(DOCS_KEY, ()), ticker, asof, documents=documents,
                          lookback_days=lookback, max_chars=max_chars, sealed=sealed)
        if inp is None:
            return _skip("alert_explainer", ticker, asof, "no_text", record)
        return _call("alert_explainer", backend, template, inp, extra, schema, alert_action,
                     record)

    return node


def build_event_classifier(backend: Backend, *, asof_col: str, record: Recorder) -> NodeFn | None:
    """Runs only on an 8-K carrying one of the register's items, or on a 10-K/10-Q with
    going-concern language when the register lists it."""
    if not _enabled("event_classifier"):
        return None
    items, going_concern = filing_items(decisions.get("llm_roles.event_classifier.filing_items"))
    phrases: dict[str, Any] | None = None
    excerpt = missing_header = excerpt_label = None
    if going_concern:
        phrases = decisions.get("llm_roles.event_classifier.going_concern_phrases")
        gc_match("", phrases)  # format check at build time
        excerpt = decisions.get("llm_roles.event_classifier.going_concern_excerpt")
        missing_header = str(decisions.get("llm_roles.event_classifier.missing_header_label"))
        excerpt_label = str(decisions.get("llm_roles.event_classifier.excerpt_label"))
    values = enum_values(decisions.get("llm_roles.event_classifier.answer_enum"))
    max_chars = int(decisions.get("llm_roles.event_classifier.max_input_chars"))
    max_tokens = int(decisions.get("llm_roles.event_classifier.max_input_tokens"))
    decisions.get("llm_roles.event_classifier.action_map")
    sealed = _sealed()
    schema = enum_schema("EventClass", values)
    template = Template.load(PROMPTS / "llm_event_classifier.md")

    def node(event: dict[str, Any]) -> dict[str, Any]:
        ticker, asof = event[TICKER_KEY], event[asof_col]
        filing = event.get(FILING_KEY)
        inp, why, flags = classifier_input(
            filing, ticker, asof, items=items, going_concern=going_concern, phrases=phrases,
            excerpt=excerpt, missing_header=missing_header, max_chars=max_chars, sealed=sealed,
            excerpt_label=excerpt_label)
        if inp is None:
            return _skip("event_classifier", ticker, asof, why, record)
        shown = ", ".join(filing.items) if filing.kind == "8-K" else GOING_CONCERN
        extra = {"answer_enum": ", ".join(str(v) for v in values), "items": shown}
        return _call("event_classifier", backend, template, inp, extra, schema,
                     classifier_action, record, flags, max_tokens=max_tokens)

    return node


def node_positions(present: Sequence[str]) -> dict[str, str]:
    """Where each present LLM node sits in the event graph (graph.llm_node_position)."""
    pos = decisions.get("graph.llm_node_position")
    if not isinstance(pos, dict):
        raise ValueError("graph.llm_node_position must map node names to pre_cases | pre_risk")
    out = {}
    for name in present:
        if name not in pos:
            raise decisions.DecisionPending(
                f"graph.llm_node_position has no entry for {name}: see llm_roles.{name}.position")
        if pos.get(name) not in POSITIONS:
            raise ValueError(f"graph.llm_node_position.{name} must be one of {POSITIONS}")
        out[name] = pos[name]
    return out
