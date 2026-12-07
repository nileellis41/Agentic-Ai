"""Non-LLM control for text_features (Nile 2026-12-07): the similarity change between a filing's
section and its comparable's, 1 - cosine of their TF-IDF vectors (sklearn defaults otherwise),
scored the same way as the LLM features. What the TF-IDF weights are fit on is
llm_roles.text_features.control_tfidf_fit (pending: this raises until it is set)."""

from __future__ import annotations

from typing import Any

import polars as pl
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

import decisions

FIT_PAIR = "each pair alone (the two sections)"
FIT_EARLIER = "all filings released before the current one"
SECTIONS = ("risk_factors", "mdna")


def cosine_change(cur: str, prior: str, corpus: list[str] | None = None) -> float:
    """1 - cosine(TF-IDF(cur), TF-IDF(prior)); weights fit on the pair, or on `corpus`."""
    vec = TfidfVectorizer().fit(corpus if corpus else [cur, prior])
    m = vec.transform([cur, prior])
    return float(1.0 - cosine_similarity(m[0], m[1])[0, 0])


def similarity_table(table: pl.DataFrame) -> pl.DataFrame:
    """One row per in-scope paired filing: date (filing), ticker, sim_change_<section> for each
    section the documents rule shows for its form (missing section: null, never filled)."""
    fit = decisions.get("llm_roles.text_features.control_tfidf_fit")
    if fit not in (FIT_PAIR, FIT_EARLIER):
        raise ValueError(f"llm_roles.text_features.control_tfidf_fit: unknown value {fit!r}")
    rows = table.sort("acceptance_et").to_dicts()
    by_acc = {r["accession"]: r for r in rows}
    out: list[dict[str, Any]] = []
    for i, r in enumerate(rows):
        p = by_acc.get(r["prior_accession"]) if r.get("prior_accession") else None
        if not r.get("in_scope") or p is None:
            continue
        rec: dict[str, Any] = {"date": r["filing_date"], "ticker": r["symbol"],
                               "accession": r["accession"]}
        for s in SECTIONS:
            a, b = r.get(s), p.get(s)
            if not a or not b:
                rec[f"sim_change_{s}"] = None
                continue
            corpus = None
            if fit == FIT_EARLIER:
                corpus = [x[s] for x in rows[:i] if x.get(s)
                          and x["acceptance_et"] < r["acceptance_et"]] + [a, b]
            rec[f"sim_change_{s}"] = cosine_change(a, b, corpus)
        out.append(rec)
    return pl.DataFrame(out, infer_schema_length=None)
