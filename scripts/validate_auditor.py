"""Auditor validation on audited events: positive and negative controls -> reports/.

    uv run --env-file .env python scripts/validate_auditor.py

OLMo seen/unseen AUC is reported as not run until corpus labels exist.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import polars as pl

from tc.agents.analyst import build_document, retrieve_releases
from tc.audit.score import load_thresholds
from tc.audit.validation import negative_control, positive_control, render_validation
from tc.config import require_set, startup
from tc.control.pipeline import _filings, _path
from tc.control.steps import build_backend


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    args = p.parse_args()

    cfg, _ = startup(args.config)
    shift = float(require_set(cfg.auditor.masking_shift, "auditor.masking_shift"))
    backend = build_backend(cfg.analyst, cfg)
    audited = pl.read_parquet(_path(cfg, "audits"))
    filings = _filings(cfg)
    thresholds = load_thresholds(cfg.paths.reports_dir / "auditor_thresholds.json")
    rows = []
    for e in audited.to_dicts():
        releases = retrieve_releases(filings, e)
        if releases is not None:
            doc = build_document(e, *releases, cfg.analyst.max_document_chars).text
            rows.append({**e, "document": doc})
    text = render_validation(
        positive_control(rows, backend, shift), negative_control(audited, thresholds)
    )
    path = cfg.paths.reports_dir / "auditor_smoke.md"
    path.write_text(text, encoding="utf-8")
    print(text)
    print(f"wrote {path}; LLM calls {backend.calls}")


if __name__ == "__main__":
    main()
