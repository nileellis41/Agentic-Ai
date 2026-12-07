"""H9 arm: seeded sample, unmasked and masked runs, stability re-runs, reports/agentic_arm.md.

    uv run --env-file .env python scripts/run_agentic_arm.py --first 20

--first stops after that many events so cost and throughput can be reviewed before the rest.
--year runs every usable event in one year instead of the pre/post sample, with no cutoffs file:

    uv run --env-file .env python scripts/run_agentic_arm.py --year 2024 --first 10

--full-evidence adds the all-tools variant (unmasked and masked) on the same events.
--stability sets how many events get the 3 stability repeats (config value when omitted);
the repeats were most of the pilot's cost.
--no-masked skips every masked run and writes to *_unmasked files, so a cheap run never
overwrites a full run's trail.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import polars as pl

from tc.agents.agentic_analyst import AgentEvent, AgentRun, run_agentic_analyst, summarize
from tc.agents.agentic_arm import (
    draw_sample,
    render_report,
    render_variant_section,
    render_year_section,
    stability,
    year_sample,
)
from tc.agents.analyst import build_document, retrieve_releases
from tc.agents.full_evidence import FullEvidenceRun, run_full_evidence
from tc.audit.mask import load_mask_meta, mask
from tc.audit.stats import premium
from tc.backtest.book import baseline_signal
from tc.backtest.quant_v2 import load_features, quant_v2_signal
from tc.config import startup
from tc.control.gates import SchemaBreaker
from tc.control.pipeline import _charge, _filings, _path, load_events, meter_from
from tc.control.router import load_cutoff, tag_period
from tc.control.steps import build_backend
from tc.tools.data_tools import data_registry
from tc.tools.masked_tools import masked_registry

STABILITY_REPEATS = 3


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--first", type=int, required=True, help="Events to run; 0 for the full sample.")
    p.add_argument("--mask-meta", type=Path, default=Path("config/mask_meta.yaml"))
    p.add_argument("--cutoffs", type=Path, default=Path("config/cutoffs.yaml"))
    p.add_argument("--year", type=int, help="One year, all usable events; skips the cutoffs file.")
    p.add_argument("--full-evidence", action="store_true", help="Also run the all-tools variant.")
    p.add_argument("--stability", type=int, help="Events with stability repeats; default config.")
    p.add_argument("--no-masked", action="store_true", help="Unmasked variants only.")
    p.add_argument("--tag", help="Model tag for output names (e.g. deepseek-v3.2), so another "
                   "model never overwrites the Claude trail.")
    args = p.parse_args()

    cfg, _ = startup(args.config)
    arm = cfg.agentic_analyst
    backend = build_backend(arm, cfg)
    filings = _filings(cfg)
    if args.year is not None:
        sample = year_sample(load_events(cfg), args.year)
    else:
        events = tag_period(load_events(cfg), load_cutoff(args.cutoffs, backend.model))
        sample = draw_sample(events, arm.sample_events, cfg.auditor.seed)
    if args.first:
        sample = sample.sample(fraction=1.0, shuffle=True, seed=cfg.auditor.seed).head(args.first)
    common = {"cfg": arm, "holdout_year": cfg.holdout_year, "data_dir": cfg.paths.data_dir}
    meter, charged = meter_from(cfg), [0, 0]
    breaker = SchemaBreaker(
        cfg.control.schema_failure_threshold, cfg.control.schema_failure_min_events,
    )
    reports = cfg.paths.reports_dir
    reports.mkdir(parents=True, exist_ok=True)
    suffix = (f"_{args.tag}" if args.tag else "") + (
        f"_{args.year}" if args.year is not None else "") + (
        "_unmasked" if args.no_masked else "")
    trail = (reports / f"agentic_arm{suffix}_runs.jsonl").open("w", encoding="utf-8")

    def log(variant: str, accession: str, run: AgentRun | FullEvidenceRun) -> None:
        """Written as it happens, so a run stopped by a breaker keeps its audit trail."""
        row = {"variant": variant, "accession": accession, **run.model_dump(mode="json")}
        trail.write(json.dumps(row) + "\n")
        trail.flush()

    runs: list[AgentRun] = []
    rows: list[dict] = []
    inputs: list[tuple[AgentEvent, str]] = []
    no_document = 0
    for e in sample.to_dicts():
        releases = retrieve_releases(filings, e)
        if releases is None:
            no_document += 1
            continue
        doc = build_document(e, *releases, cfg.analyst.max_document_chars).text
        event = AgentEvent(symbol=e["symbol"], decision_ts=e["decision_ts"], document=doc)
        run = run_agentic_analyst(event, backend=backend, registry=data_registry(), **common)
        log("unmasked", e["accession"], run)
        breaker.record(run.output is not None)
        masked = None
        if not args.no_masked:
            meta = load_mask_meta(args.mask_meta, e["symbol"])
            masked = run_agentic_analyst(
                AgentEvent(symbol=e["symbol"], decision_ts=e["decision_ts"],
                           document=mask(doc, meta), mask_meta=meta),
                backend=backend, registry=masked_registry(), **common,
            )
            log("masked", e["accession"], masked)
            breaker.record(masked.output is not None)
        _charge(meter, backend, charged)
        runs.append(run)
        inputs.append((event, e["accession"]))
        row = {
            "symbol": e["symbol"], "accession": e["accession"], "period": e["period"],
            "ret_reaction": e["ret_reaction"],
            "score": run.output.score if run.output else None,
            "masked_score": masked.output.score if masked and masked.output else None,
        }
        if args.full_evidence:
            full_args = {"backend": backend, "cfg": arm, "evidence": cfg.full_evidence,
                         "holdout_year": cfg.holdout_year, "data_dir": cfg.paths.data_dir}
            full = run_full_evidence(event, **full_args)
            log("full", e["accession"], full)
            breaker.record(full.output is not None)
            row["full_score"] = full.output.score if full.output else None
            if not args.no_masked:
                full_masked = run_full_evidence(
                    AgentEvent(symbol=e["symbol"], decision_ts=e["decision_ts"],
                               document=mask(doc, meta), mask_meta=meta),
                    **full_args,
                )
                log("full_masked", e["accession"], full_masked)
                breaker.record(full_masked.output is not None)
                row["full_masked_score"] = (
                    full_masked.output.score if full_masked.output else None)
            _charge(meter, backend, charged)
        rows.append(row)

    # Stability calls the uncached endpoint on purpose: identical inputs, fresh model output.
    repeats: list[list[AgentRun]] = []
    n_stable = arm.stability_events if args.stability is None else args.stability
    for event, accession in inputs[:n_stable]:
        attempts = []
        for attempt in range(STABILITY_REPEATS):
            repeat = run_agentic_analyst(
                event, backend=backend.inner, registry=data_registry(), **common
            )
            meter.add(repeat.input_tokens, repeat.output_tokens,
                      repeat.cache_write_tokens, repeat.cache_read_tokens)
            log(f"stability_{attempt}", accession, repeat)
            attempts.append(repeat)
        repeats.append(attempts)
    trail.close()
    all_scores = ["score", "masked_score", "full_score", "full_masked_score"]
    agentic = pl.DataFrame(rows, schema_overrides=dict.fromkeys(
        [c for c in all_scores if rows and c in rows[0]], pl.Float64))
    # No-LLM quant sleeve on the same events: OLS on surprises, fit on calibration_window only.
    quant, _ = baseline_signal(load_events(cfg), cfg)
    agentic = agentic.join(
        quant.select("accession", pl.col("signal").alias("quant_score")), on="accession",
        how="left",
    )
    all_scores.append("quant_score")
    # Quant arm v2: v1 inputs plus prior-quarter EDGAR financials, per group, same window.
    events = load_events(cfg)
    quant_v2, _ = quant_v2_signal(events, load_features(cfg, events), cfg)
    agentic = agentic.join(
        quant_v2.select("accession", pl.col("signal").alias("quant_v2_score")),
        on="accession", how="left",
    )
    all_scores.append("quant_v2_score")
    scores = [c for c in all_scores if c in agentic.columns
              and not (args.no_masked and "masked" in c)]
    fixed_path = _path(cfg, "audits")
    premium_fixed = None
    if fixed_path.exists():
        keys = agentic.select("symbol", "accession")
        premium_fixed = premium(pl.read_parquet(fixed_path).join(keys, on=["symbol", "accession"]))
    text = render_report(summarize(runs), premium_fixed, premium(agentic),
                         stability(repeats) if repeats else None, no_document=no_document)
    if args.year is not None and not args.no_masked:
        text += render_year_section(agentic, args.year)
    text += render_variant_section(agentic, scores)
    text += (f"{chr(10)}Cost this run: ${meter.spent_usd:.2f} "
             f"(fresh calls only; disk-cache hits are free).{chr(10)}")
    out = reports / f"agentic_arm{suffix}.md"
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}; LLM calls {backend.calls}")


if __name__ == "__main__":
    main()
