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
import typing
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    ValidationError,
    create_model,
)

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


def _diff_lists(current: str, prior: str) -> tuple[list[str], list[str]]:
    a, b = sentences(prior), sentences(current)
    added, removed = [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag in ("replace", "delete"):
            removed += a[i1:i2]
        if tag in ("replace", "insert"):
            added += b[j1:j2]
    return added, removed


def sentence_diff(current: str, prior: str) -> tuple[str, str]:
    """(sentences added in `current`, sentences removed from `prior`), in document order."""
    added, removed = _diff_lists(current, prior)
    return "\n".join(added), "\n".join(removed)


# --- cleaned sentence diff (llm_roles.text_features.change_method, Nile 2026-12-08, item 35) ----
# Definitions are those of the item-29 diagnosis of the over-limit diffs.

CLEANED_DIFF = "cleaned_sentence_diff"
# llm_roles.text_features.near_duplicate_measure: the measure of difflib.get_close_matches
NEAR_DUP_MEASURE = ("difflib.SequenceMatcher(None, removed, added).ratio(): characters, Python "
                    "difflib defaults (autojunk on), as difflib.get_close_matches")
_MONTHS = (r"\b(january|february|march|april|may|june|july|august|september|october|november|"
           r"december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b\.?")
_NUMBER = re.compile(r"\$?\(?\d[\d,]*(\.\d+)?\)?%?|" + _MONTHS, re.I)  # numbers, dates, months
_NUMCELL = re.compile(r"^[\s$()\d,.%—–-]+$")
_BULLET = "•"


def _nows(s: str) -> str:
    return re.sub(r"\s+", "", s)


def _mask(s: str) -> str:
    return _NUMBER.sub("#", s)


def number_table_span(s: str) -> tuple[int, int] | None:
    """(start, end) of a number table in a sentence, else None. A sentence with at least three
    '|' holds a table from its first to its last '|'; the table is a number table when at least
    half of its non-empty cells (a bullet cell '•' is not counted) are numbers ($, parentheses,
    digits, commas, points, %, dashes), or when it has no such cell. Bullet lists rendered as
    '| | • | text' have text cells: prose, kept."""
    if s.count("|") < 3:
        return None
    a, b = s.index("|"), s.rindex("|") + 1
    cells = [c.strip() for c in s[a:b].split("|") if c.strip() and c.strip() != _BULLET]
    if cells and sum(bool(_NUMCELL.match(c)) for c in cells) / len(cells) < 0.5:
        return None
    return a, b


def changed_words(old: str, new: str) -> str:
    """The words that differ between two sentences: '"old words" -> "new words"', '; '-joined."""
    o, n = old.split(), new.split()
    parts = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=o, b=n, autojunk=False).get_opcodes():
        if tag != "equal":
            parts.append(f'"{" ".join(o[i1:i2])}" -> "{" ".join(n[j1:j2])}"')
    return "; ".join(parts)


def edited_line(old: str, new: str) -> str:
    """One line for a near-duplicate pair: the new sentence plus the words that changed."""
    return f"edited: {new} (changed: {changed_words(old, new)})"


def _close(sm: difflib.SequenceMatcher, threshold: float) -> float | None:
    """The pair's ratio if at least `threshold` (upper bounds first, as get_close_matches)."""
    if sm.real_quick_ratio() >= threshold and sm.quick_ratio() >= threshold:
        r = sm.ratio()
        if r >= threshold:
            return r
    return None


def cleaned_sentence_diff(current: str, prior: str, *, threshold: float
                          ) -> tuple[list[str], list[str], list[str]]:
    """(added, removed, edited) after the item-35 cleanup of the sentence diff, per section:
    1. moved: a sentence identical to one on the other side's full text is dropped
    2. reformatting only: a sentence whose text without whitespace occurs in the other side's
       full text without whitespace is dropped
    3. number tables (`number_table_span`) are cut out of a sentence; nothing left: dropped
    4. number-only changes (same sentence once numbers, dates and month names are masked as on
       the other side's list) are kept as they are, added and removed
    5. near-duplicates: each added sentence is paired with the most similar removed sentence not
       yet paired (ratio >= threshold, NEAR_DUP_MEASURE; ties: the earlier one); each pair becomes
       one `edited_line` and leaves both lists.
    Lists keep document order; edited lines follow the added sentences' order."""
    a_raw, r_raw = _diff_lists(current, prior)
    cur_s, pri_s = sentences(current), sentences(prior)

    def keep(side: list[str], other_full: list[str]) -> list[str]:
        other_set, other_nows = set(other_full), _nows(" ".join(other_full))
        out = []
        for s in side:
            if s in other_set:
                continue  # moved
            if _nows(s) and _nows(s) in other_nows:
                continue  # reformatting only
            span = number_table_span(s)
            if span is not None:
                s = " ".join(p for p in (s[:span[0]].strip(), s[span[1]:].strip()) if p)
            if s:
                out.append(s)
        return out

    added, removed = keep(a_raw, pri_s), keep(r_raw, cur_s)
    masked_r, masked_a = {_mask(x) for x in removed}, {_mask(x) for x in added}
    num_a = {i for i, s in enumerate(added) if _mask(s) != s and _mask(s) in masked_r}
    num_r = {j for j, s in enumerate(removed) if _mask(s) != s and _mask(s) in masked_a}
    used: set[int] = set()
    pairs: dict[int, int] = {}
    free_r = [j for j in range(len(removed)) if j not in num_r]
    sm = difflib.SequenceMatcher(None)
    for i, s in enumerate(added):
        if i in num_a:
            continue
        sm.set_seq2(s)
        best, best_j = None, None
        for j in free_r:
            if j in used:
                continue
            sm.set_seq1(removed[j])
            r = _close(sm, threshold)
            if r is not None and (best is None or r > best):
                best, best_j = r, j
        if best_j is not None:
            used.add(best_j)
            pairs[i] = best_j
    # identical once number tables are cut out: the change was inside the table, dropped
    edited = [edited_line(removed[j], added[i]) for i, j in pairs.items()
              if removed[j] != added[i]]
    return ([s for i, s in enumerate(added) if i not in pairs],
            [s for j, s in enumerate(removed) if j not in used], edited)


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
    sealed: int, near_duplicate: tuple[str, float] | None = None,
) -> tuple[NodeInput | None, str | None]:
    """The latest 10-K/10-Q released before `asof` against its comparable filing (the table's
    prior pointer), per section, as sentences added and removed, under section headers; with
    cleaned_sentence_diff also the near-duplicate pairs as edited lines (`near_duplicate` =
    (measure, threshold) from the register). Returns (input, None) or (None, skip reason), each
    skip counted, nothing filled: no_filing, missing_prior_year_filing, section_missing. The
    length limit is applied to the rendered prompt (llm_roles.text_features.max_input_tokens)."""
    if documents not in FEATURE_DOCS:
        raise ValueError(f"llm_roles.text_features.documents: unknown value {documents!r}")
    method = _choice(change_method)
    if method not in ("sentence_diff", CLEANED_DIFF):
        raise ValueError(f"llm_roles.text_features.change_method: {change_method!r} not built")
    if method == CLEANED_DIFF:
        if near_duplicate is None or near_duplicate[0] != NEAR_DUP_MEASURE:
            raise ValueError(f"near-duplicate measure must be {NEAR_DUP_MEASURE!r}, "
                             f"got {near_duplicate!r}")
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
        head = (f"{SECTION_LABEL[name]}, {cur.kind} filed {cur.release_ts:%Y-%m-%d} vs "
                f"{p.kind} filed {p.release_ts:%Y-%m-%d} ({cur.pair_gap} earlier)")
        if method == CLEANED_DIFF:
            add, rem, edit = cleaned_sentence_diff(cur.sections[name], p.sections[name],
                                                   threshold=float(near_duplicate[1]))
            sections += [(f"{head}: sentences added", "\n".join(add)),
                         (f"{head}: sentences removed", "\n".join(rem)),
                         (f"{head}: sentences edited", "\n".join(edit))]
        else:
            added, removed = sentence_diff(cur.sections[name], p.sections[name])
            sections += [(f"{head}: sentences added", added),
                         (f"{head}: sentences removed", removed)]
    return NodeInput(ticker=ticker, asof=asof, sections=tuple(sections)), None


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
    missing_header: str | None, sealed: int, excerpt_label: str | None = None,
) -> tuple[NodeInput | None, str | None, tuple[str, ...]]:
    """The event's filing, if public before `asof` and either an 8-K carrying one of the items,
    or (going-concern trigger on) a 10-K/10-Q with a sentence matching the phrases: then each
    matching paragraph under its section header (llm_roles.event_classifier.missing_header_label
    when no Item heading precedes it: kept, flagged section_header_missing), each excerpt headed
    by llm_roles.event_classifier.excerpt_label (<form> and <YYYY-MM-DD> filled in).
    Returns (input, None, flags) or (None, skip reason, ()): no_listed_item. The length limit is
    applied to the rendered prompt (llm_roles.event_classifier.max_input_tokens): never cut."""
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


def _json_integer(v: Any) -> Any:  # noqa: ANN401
    """Integer enum fields: a JSON integer only (true/false and decimals such as 0.0 are
    rejected); text forms are converted before validation (llm_roles.answer_parsing)."""
    if type(v) is not int:
        raise ValueError(f"must be a JSON integer, got {v!r}")
    return v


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
            vals = enum_values(f["values"])
            lit = Literal[vals]
            if all(isinstance(v, int) for v in vals):  # JSON integers only: no true/false, 0.0
                lit = Annotated[lit, BeforeValidator(_json_integer)]
            spec[name] = (lit, ...)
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


QUOTE_RULES = ("word_for_word", "letters_digits", "letters_digits_ellipsis")
PARSING_RULES = ("strict", "text_values", "text_values_and_extract")
_ELLIPSIS = re.compile(r"\.\.\.|…")


@dataclass(frozen=True)
class QuoteRule:
    """llm_roles.evidence_quote_match. word_for_word: the quote occurs in the input as is.
    letters_digits: the quote's words (runs of letters and digits, NFKC, lower case) occur in
    the input's words as a whole-word sequence: hyphen and space characters, quote marks,
    bullets, other punctuation and spacing are ignored. letters_digits_ellipsis: also pieces
    joined with '...', each piece found that way, at least `piece_min_chars` letters and digits
    long, in the input in the quote's order, not overlapping."""

    rule: str
    piece_min_chars: int = 0

    @staticmethod
    def from_register(value: Any) -> QuoteRule:  # noqa: ANN401
        if not isinstance(value, dict) or value.get("rule") not in QUOTE_RULES:
            raise ValueError(f"llm_roles.evidence_quote_match: rule must be one of "
                             f"{QUOTE_RULES}, got {value!r}")
        if value["rule"] != "letters_digits_ellipsis":
            return QuoteRule(value["rule"])
        if value.get("ellipsis_pieces_in_order") is not True:
            raise ValueError("llm_roles.evidence_quote_match: only ellipsis_pieces_in_order: "
                             "true is implemented")
        return QuoteRule(value["rule"], int(value["ellipsis_piece_min_chars"]))


def _words(s: str) -> str:
    return " ".join(re.findall(r"[0-9a-z]+", unicodedata.normalize("NFKC", s).lower()))


def quote_found(q: str, source: str, rule: QuoteRule, source_words: str | None = None) -> bool:
    if not q.strip():
        return False
    if q in source:
        return True
    if rule.rule == "word_for_word":
        return False
    sw = f" {_words(source) if source_words is None else source_words} "
    qw = _words(q)
    if qw and f" {qw} " in sw:
        return True
    if rule.rule != "letters_digits_ellipsis":
        return False
    pieces = [p for p in (_words(x) for x in _ELLIPSIS.split(unicodedata.normalize("NFKC", q)))
              if p]
    if len(pieces) < 2 or any(len(p.replace(" ", "")) < rule.piece_min_chars for p in pieces):
        return False
    pos = 0
    for p in pieces:
        i = sw.find(f" {p} ", pos)
        if i < 0:
            return False
        pos = i + len(p) + 1  # the next piece may start at this piece's trailing space
    return True


def missing_quotes(quotes: Sequence[str], source: str,
                   rule: QuoteRule = QuoteRule("word_for_word")) -> list[str]:
    """Quotes not found in the input under `rule` (empty quotes count as missing)."""
    sw = None if rule.rule == "word_for_word" else _words(source)
    return [q for q in quotes if not quote_found(q, source, rule, sw)]


def _json_objects(s: str) -> tuple[list[Any], str]:
    """Top-level JSON objects in `s`, and the text outside them."""
    dec, objs, rest, i = json.JSONDecoder(), [], [], 0
    while (j := s.find("{", i)) >= 0:
        try:
            obj, end = dec.raw_decode(s, j)
        except json.JSONDecodeError:
            rest.append(s[i:j + 1])
            i = j + 1
            continue
        rest.append(s[i:j])
        objs.append(obj)
        i = end
    rest.append(s[i:])
    return objs, "".join(rest)


def _text_values(obj: Any, schema: type[Answer]) -> Any:  # noqa: ANN401
    """Enum fields with integer values: exactly "-1", "0", "1" (as listed) -> the integer; bool
    fields: exactly "true" / "false" -> the bool. Nothing else is converted."""
    if not isinstance(obj, dict):
        return obj
    out = dict(obj)
    for name, f in schema.model_fields.items():
        v = out.get(name)
        if not isinstance(v, str):
            continue
        if typing.get_origin(f.annotation) is Literal:
            ints = {str(x): x for x in typing.get_args(f.annotation)
                    if isinstance(x, int) and not isinstance(x, bool)}
            if v in ints:
                out[name] = ints[v]
        elif f.annotation is bool and v in ("true", "false"):
            out[name] = v == "true"
    return out


def parse_answer(text: str, schema: type[Answer], source: str, *, quote_rule: QuoteRule | None = None,
                 parsing: str | None = None) -> tuple[Answer | None, str | None]:
    """(answer, None) or (None, why). Rules default to the register (llm_roles.answer_parsing,
    llm_roles.evidence_quote_match). strict: one JSON object, a single ``` fence allowed.
    text_values: also "-1"/"0"/"1" and "true"/"false" written as text (_text_values).
    text_values_and_extract: also the one JSON object taken out of text around it, when the
    reply holds exactly one and no other brace."""
    if quote_rule is None:
        quote_rule = QuoteRule.from_register(decisions.get("llm_roles.evidence_quote_match"))
    if parsing is None:
        parsing = (decisions.get("llm_roles.answer_parsing") or {}).get("rule")
    if parsing not in PARSING_RULES:
        raise ValueError(f"llm_roles.answer_parsing: rule must be one of {PARSING_RULES}")
    s = text.strip()
    m = _FENCE.match(s)
    if m:
        s = m.group(1).strip()
    try:
        obj = json.loads(s)
    except json.JSONDecodeError:
        if parsing != "text_values_and_extract":
            return None, "not_json"
        objs, rest = _json_objects(text)
        if len(objs) > 1:
            return None, "several_json_objects"
        if len(objs) != 1 or "{" in rest or "}" in rest:
            return None, "not_json"
        obj = objs[0]
    if parsing != "strict":
        obj = _text_values(obj, schema)
    try:
        ans = schema.model_validate(obj)
    except ValidationError as exc:
        return None, f"schema: {exc.errors()[0]['msg']}"
    bad = missing_quotes(ans.evidence, source, quote_rule)
    if bad:
        return None, f"quote_not_in_input: {bad[0][:80]!r}"
    return ans, None


def strict_valid(text: str, schema: type[Answer], source: str) -> bool:
    """evaluation.strict_validity_report: valid under its strict rules (reported next to the
    results; the results use the register's rules)."""
    v = decisions.get("evaluation.strict_validity_report")
    ans, _ = parse_answer(text, schema, source,
                          quote_rule=QuoteRule.from_register({"rule": v["quote_match"]}),
                          parsing=v["answer_parsing"])
    return ans is not None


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


class PromptNotCountedError(KeyError):
    """A rendered prompt has no token count for every served model (count table stale)."""


def served_models() -> tuple[str, ...]:
    """Every served model (models.primary + models.additional): the run-or-skip decision takes
    the highest count over all of them (Nile 2026-12-08, item 36)."""
    return tuple(decisions.get("models.primary")) + tuple(decisions.get("models.additional"))


@dataclass(frozen=True)
class TokenTable:
    """Token counts of rendered prompts: prompt_hash -> {served model: tokens}, each counted with
    that model's own tokenizer and chat template (system + user message, generation prompt), as
    written by hpc/count_prompt_tokens.py."""

    table: dict[str, dict[str, int]]
    models: tuple[str, ...]

    def counts(self, messages: list[dict[str, str]]) -> dict[str, int]:
        row = self.table.get(prompt_hash(messages))
        if row is None or set(row) != set(self.models):
            raise PromptNotCountedError(
                f"prompt {prompt_hash(messages)[:12]} is not counted for every served model "
                f"{list(self.models)}: render and count the prompts again (hpc/README.md)")
        return dict(row)


def run_or_skip(counts: dict[str, int], limit: int) -> tuple[bool, int, str]:
    """(runs, highest count, model with the highest count). One decision per event: the prompt
    runs on every model when the highest count over the served models is within the limit."""
    model = max(sorted(counts), key=lambda m: counts[m])
    return counts[model] <= limit, counts[model], model


@dataclass(frozen=True)
class PromptSpec:
    """A node's prompt, built from the register without its token limit: `prepare` turns an
    event into (input, skip reason, extra template fields, flags); `messages` renders it."""

    node: str
    template: Template
    schema: type[Answer]
    action: Callable[[Answer], Any]
    prepare: Callable[[dict[str, Any]], tuple[NodeInput | None, str | None, dict[str, str],
                                                tuple[str, ...]]]

    def messages(self, inp: NodeInput, extra: dict[str, str]) -> list[dict[str, str]]:
        fields = {"ticker": inp.ticker, "decision_date": f"{inp.asof:%Y-%m-%d}",
                  "documents": inp.text(), **extra}
        check_text_only(fields)
        return self.template.render(fields)

    def render(self, event: dict[str, Any]) -> tuple[list[dict[str, str]] | None, str | None]:
        inp, why, extra, _ = self.prepare(event)
        return (None, why) if inp is None else (self.messages(inp, extra), None)


def _call(
    spec: PromptSpec, backend: Backend, inp: NodeInput, extra: dict[str, str], record: Recorder,
    flags: tuple[str, ...], limit: int, tokens: TokenTable, event_id: Any = None,  # noqa: ANN401
) -> dict[str, Any]:
    """`limit` (llm_roles.<node>.max_input_tokens): the rendered prompt's highest token count
    over every served model (`tokens`) decides, once per event, whether it runs; over the limit
    it is skipped and counted as over_limit on every model, never cut. When the backend can
    count (vLLM /tokenize), its own count is recorded next to the table's."""
    messages = spec.messages(inp, extra)
    counts = tokens.counts(messages)
    runs, top, top_model = run_or_skip(counts, limit)
    base = {"node": spec.node, "event_id": event_id, "ticker": inp.ticker,
            "asof": inp.asof.isoformat(), "prompt_tokens": counts, "prompt_tokens_max": top,
            "prompt_tokens_max_model": top_model,
            "max_input_tokens": limit}
    if not runs:
        res = {**base, "ran": False, "skip_reason": "over_limit", "valid": False, "answer": None,
               "action": None}
        record(res)
        return res
    inner = getattr(backend, "inner", backend)  # a cache wrapper counts with its inner model
    count = getattr(inner, "count_prompt_tokens", None)
    out = backend.complete(messages)
    ans, why = parse_answer(out.text, spec.schema, inp.text())
    res = {
        **base, "ran": True, "skip_reason": None, "model": backend.model,
        "prompt_hash": prompt_hash(messages), "model_version": out.model_version,
        "prompt_tokens_server": None if count is None else int(count(messages)),
        "raw": out.text, "finish_reason": out.finish_reason, "input_tokens": out.input_tokens,
        "output_tokens": out.output_tokens, "valid": ans is not None, "invalid_reason": why,
        "valid_strict": strict_valid(out.text, spec.schema, inp.text()),
        "answer": None if ans is None else ans.model_dump(),
        "action": None if ans is None else spec.action(ans), "flags": list(flags),
    }
    record(res)
    return res


def _skip(node: str, ticker: str, asof: datetime, why: str, record: Recorder,
          event_id: Any = None) -> dict[str, Any]:  # noqa: ANN401
    res = {"node": node, "event_id": event_id, "ticker": ticker, "asof": asof.isoformat(),
           "ran": False,
           "skip_reason": why, "valid": False, "answer": None, "action": None}
    record(res)
    return res


def _enabled(node: str) -> bool:
    on = decisions.get(f"llm_roles.{node}.enabled")
    if not isinstance(on, bool):
        raise ValueError(f"llm_roles.{node}.enabled must be true or false")
    return on


def text_features_spec(asof_col: str) -> PromptSpec | None:
    """The text_features prompt from the register (everything but the token limit). None when
    the node is off. Raises DecisionPending while a key it reads is pending."""
    if not _enabled("text_features"):
        return None
    fields = decisions.get("llm_roles.text_features.fields")
    documents = decisions.get("llm_roles.text_features.documents")
    change_method = decisions.get("llm_roles.text_features.change_method")
    near = None
    if _choice(change_method) == CLEANED_DIFF:
        near = (str(decisions.get("llm_roles.text_features.near_duplicate_measure")),
                float(decisions.get("llm_roles.text_features.near_duplicate_threshold")))
    decisions.get("llm_roles.text_features.action_map")
    if decisions.get("llm_roles.text_features.skip_without_prior_year") is not True:
        raise NotImplementedError("only the approved skip rule is built: no prior-year filing "
                                  "means skip and count as missing")
    sealed = _sealed()
    extra = {"field_spec": field_spec_text(fields),
             "answer_format": json.dumps({**{k: f"<{k}>" for k in fields},
                                          "evidence": ["exact quote", "..."]})}

    def prepare(event: dict[str, Any]) -> tuple[NodeInput | None, str | None, dict[str, str],
                                                tuple[str, ...]]:
        inp, why = text_features_input(event.get(DOCS_KEY, ()), event[TICKER_KEY],
                                       event[asof_col], documents=documents,
                                       change_method=change_method, sealed=sealed,
                                       near_duplicate=near)
        return inp, why, extra, ()

    return PromptSpec("text_features", Template.load(PROMPTS / "llm_text_features.md"),
                      features_schema(fields), text_features_action, prepare)


def event_classifier_spec(asof_col: str) -> PromptSpec | None:
    """The event_classifier prompt from the register (everything but the token limit)."""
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
    decisions.get("llm_roles.event_classifier.action_map")
    sealed = _sealed()

    def prepare(event: dict[str, Any]) -> tuple[NodeInput | None, str | None, dict[str, str],
                                                tuple[str, ...]]:
        filing = event.get(FILING_KEY)
        inp, why, flags = classifier_input(
            filing, event[TICKER_KEY], event[asof_col], items=items, going_concern=going_concern,
            phrases=phrases, excerpt=excerpt, missing_header=missing_header, sealed=sealed,
            excerpt_label=excerpt_label)
        if inp is None:
            return None, why, {}, ()
        shown = ", ".join(filing.items) if filing.kind == "8-K" else GOING_CONCERN
        return inp, None, {"answer_enum": ", ".join(str(v) for v in values),
                           "items": shown}, flags

    return PromptSpec("event_classifier", Template.load(PROMPTS / "llm_event_classifier.md"),
                      enum_schema("EventClass", values), classifier_action, prepare)


SPECS = {"text_features": text_features_spec, "event_classifier": event_classifier_spec}


def _limited_node(spec: PromptSpec, backend: Backend, record: Recorder, asof_col: str,
                  tokens: TokenTable) -> NodeFn:
    limit = int(decisions.get(f"llm_roles.{spec.node}.max_input_tokens"))
    served = served_models()
    if set(tokens.models) != set(served):
        raise ValueError(f"token counts are for {sorted(tokens.models)}, the served models are "
                         f"{sorted(served)}: count the prompts for every served model")

    def node(event: dict[str, Any]) -> dict[str, Any]:
        ticker, asof = event[TICKER_KEY], event[asof_col]
        inp, why, extra, flags = spec.prepare(event)
        if inp is None:
            return _skip(spec.node, ticker, asof, why, record,  # counted as missing
                         event.get("event_id"))
        return _call(spec, backend, inp, extra, record, flags, limit, tokens,
                     event.get("event_id"))

    return node


def build_text_features(backend: Backend, *, asof_col: str, record: Recorder,
                        tokens: TokenTable) -> NodeFn | None:
    """None when llm_roles.text_features.enabled is false. Raises DecisionPending while pending."""
    spec = text_features_spec(asof_col)
    return None if spec is None else _limited_node(spec, backend, record, asof_col, tokens)


def build_alert_explainer(backend: Backend, *, asof_col: str, record: Recorder,
                          tokens: TokenTable | None = None) -> NodeFn | None:
    """Runs only when the graph's gate signal (graph.gate.signal: one gate, Nile 2026-12-07) is
    among the event's fired signals. It has no token limit yet (`tokens` is not used)."""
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
        fields = {"ticker": inp.ticker, "decision_date": f"{inp.asof:%Y-%m-%d}",
                  "documents": inp.text(), **extra}
        check_text_only(fields)
        messages = template.render(fields)
        out = backend.complete(messages)
        ans, why = parse_answer(out.text, schema, inp.text())
        res = {"node": "alert_explainer", "ticker": ticker, "asof": asof.isoformat(),
               "ran": True, "skip_reason": None, "model": backend.model,
               "prompt_hash": prompt_hash(messages), "model_version": out.model_version,
               "raw": out.text, "finish_reason": out.finish_reason,
               "input_tokens": out.input_tokens, "output_tokens": out.output_tokens,
               "valid": ans is not None, "invalid_reason": why,
               "valid_strict": strict_valid(out.text, schema, inp.text()),
               "answer": None if ans is None else ans.model_dump(),
               "action": None if ans is None else alert_action(ans), "flags": []}
        record(res)
        return res

    return node


def build_event_classifier(backend: Backend, *, asof_col: str, record: Recorder,
                           tokens: TokenTable) -> NodeFn | None:
    """Runs only on an 8-K carrying one of the register's items, or on a 10-K/10-Q with
    going-concern language when the register lists it."""
    spec = event_classifier_spec(asof_col)
    return None if spec is None else _limited_node(spec, backend, record, asof_col, tokens)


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
