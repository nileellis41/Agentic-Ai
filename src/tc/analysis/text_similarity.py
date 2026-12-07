"""Non-LLM control for text_features (Nile 2026-12-07): the similarity change between a filing's
section and its comparable's, 1 - cosine of their TF-IDF vectors, scored the same way as the LLM
features.

TF-IDF weights (llm_roles.text_features.control_tfidf_fit, approved): fit on 2016-2019 filings
only, one vocabulary per section, frozen. `fit_control` fits on the in-scope filings filed in
FIT_YEARS (sklearn defaults otherwise) and `save_control` freezes the vocabulary and IDF weights
to JSON with their SHA-256; `similarity_table` only transforms with the frozen weights.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

import decisions

FIT_RULE = "2016-2019 filings only, one vocabulary per section, frozen"
FIT_YEARS = (2016, 2019)
SECTIONS = ("risk_factors", "mdna")
# The sections the LLM sees (llm_roles.text_features.documents): Item 1A from 10-K only.
FORMS = {"risk_factors": ("10-K",), "mdna": ("10-K", "10-Q")}


def _rule() -> None:
    fit = decisions.get("llm_roles.text_features.control_tfidf_fit")
    if fit != FIT_RULE:
        raise ValueError(f"llm_roles.text_features.control_tfidf_fit: {fit!r} not built")


def fit_control(table: pl.DataFrame) -> dict[str, TfidfVectorizer]:
    """One vectorizer per section, fit on in-scope filings filed in 2016-2019."""
    _rule()
    lo, hi = FIT_YEARS
    fit = table.filter(pl.col("in_scope") & pl.col("filing_date").dt.year().is_between(lo, hi))
    out = {}
    for s in SECTIONS:
        docs = [t for t in fit.filter(pl.col("form").is_in(FORMS[s]))[s].to_list() if t]
        if not docs:
            raise ValueError(f"no {s} text in {lo}-{hi} to fit the control on")
        out[s] = TfidfVectorizer().fit(docs)
    return out


def save_control(vecs: dict[str, TfidfVectorizer], folder: Path) -> dict[str, str]:
    """Freeze: vocabulary and IDF per section to JSON; returns each file's SHA-256."""
    folder.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for s, v in vecs.items():
        blob = json.dumps({"vocabulary": {k: int(i) for k, i in v.vocabulary_.items()},
                           "idf": [float(x) for x in v.idf_], "fit_years": list(FIT_YEARS)},
                          sort_keys=True).encode()
        (folder / f"tfidf_{s}.json").write_bytes(blob)
        hashes[s] = hashlib.sha256(blob).hexdigest()
    return hashes


def load_control(folder: Path) -> dict[str, TfidfVectorizer]:
    out = {}
    for s in SECTIONS:
        d = json.loads((folder / f"tfidf_{s}.json").read_text(encoding="utf-8"))
        v = TfidfVectorizer(vocabulary=d["vocabulary"])
        v.fit([" ".join(d["vocabulary"])])  # sets the vocabulary; IDF is replaced below
        v.idf_ = np.asarray(d["idf"])
        out[s] = v
    return out


def cosine_change(cur: str, prior: str, vec: TfidfVectorizer) -> float:
    """1 - cosine(TF-IDF(cur), TF-IDF(prior)) with frozen weights."""
    m = vec.transform([cur, prior])
    return float(1.0 - cosine_similarity(m[0], m[1])[0, 0])


def similarity_table(table: pl.DataFrame, vecs: dict[str, TfidfVectorizer]) -> pl.DataFrame:
    """One row per in-scope paired filing: date (filing), ticker, accession, sim_change_<section>
    for the sections its form shows (a section missing on either side: null, never filled)."""
    _rule()
    by_acc = {r["accession"]: r for r in table.iter_rows(named=True)}
    out: list[dict[str, Any]] = []
    for r in table.filter(pl.col("in_scope")).iter_rows(named=True):
        p = by_acc.get(r["prior_accession"]) if r.get("prior_accession") else None
        if p is None:
            continue
        rec: dict[str, Any] = {"date": r["filing_date"], "ticker": r["symbol"],
                               "accession": r["accession"]}
        for s in SECTIONS:
            if r["form"] not in FORMS[s]:  # not shown for this form: null
                rec[f"sim_change_{s}"] = None
                continue
            a, b = r.get(s), p.get(s)
            rec[f"sim_change_{s}"] = cosine_change(a, b, vecs[s]) if a and b else None
        out.append(rec)
    return pl.DataFrame(out, infer_schema_length=None)
