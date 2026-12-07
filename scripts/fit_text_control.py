"""Fit and freeze the text_features similarity control (llm_roles.text_features.control_tfidf_fit:
2016-2019 filings only, one vocabulary per section, frozen). Writes the vocabulary and IDF
weights per section to data/parquet/text_features/control/ and their SHA-256s to
reports/text_features/control_freeze.json. Refuses to overwrite a frozen control.

    uv run python scripts/fit_text_control.py
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import polars as pl

from tc.analysis.text_similarity import FIT_YEARS, FORMS, fit_control, save_control

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / "data" / "parquet" / "text_features" / "periodic_filings.parquet"
FOLDER = ROOT / "data" / "parquet" / "text_features" / "control"
RECORD = ROOT / "reports" / "text_features" / "control_freeze.json"


def main() -> None:
    if RECORD.exists():
        raise SystemExit(f"{RECORD.relative_to(ROOT)} exists: the control is frozen")
    table = pl.read_parquet(TABLE)
    vecs = fit_control(table)
    hashes = save_control(vecs, FOLDER)
    lo, hi = FIT_YEARS
    fit = table.filter(pl.col("in_scope") & pl.col("filing_date").dt.year().is_between(lo, hi))
    RECORD.write_text(json.dumps({
        "frozen_at": datetime.now().isoformat(timespec="seconds"), "fit_years": [lo, hi],
        "documents": {s: int(fit.filter(pl.col("form").is_in(FORMS[s]))[s].is_not_null().sum())
                      for s in vecs},
        "vocabulary_size": {s: len(v.vocabulary_) for s, v in vecs.items()},
        "sha256": hashes}, indent=1), encoding="utf-8")
    print(RECORD.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
