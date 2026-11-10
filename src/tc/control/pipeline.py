"""Pipeline steps wired to the state machine. Scores, audits and positions land in parquet."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import polars as pl

from tc.agents.analyst import build_document, retrieve_releases, score_document
from tc.agents.auditor import audit_event
from tc.agents.risk_manager import (
    Position,
    RiskParams,
    classify_scenario,
    scale_residual,
    size_position,
)
from tc.audit.counterfactual import (
    CounterfactualError,
    CounterfactualMeta,
    Flip,
    counterfactual,
)
from tc.audit.mask import Figure, MaskMeta, load_mask_meta, mask
from tc.audit.residual import add_residuals, fit_residual_model
from tc.audit.score import Thresholds, fit_thresholds, m_contam, quantile, save_thresholds
from tc.config import Config, require_set
from tc.control.gates import CostMeter, SchemaBreaker, require_sealed_holdout
from tc.data.store import read_dataset
from tc.events.build import events_path, in_window
from tc.llm.backend import CachedBackend


def _path(cfg: Config, name: str) -> Path:
    return cfg.paths.data_dir / "parquet" / name / "all.parquet"


def load_events(cfg: Config, *, unsealed: bool = False) -> pl.DataFrame:
    path = events_path(cfg.paths.data_dir)
    if not path.exists():
        raise FileNotFoundError(f"{path} does not exist; build the event table first")
    df = pl.read_parquet(path)
    require_sealed_holdout(df, unsealed=unsealed)
    return df


def _filings(cfg: Config) -> pl.DataFrame:
    filings = read_dataset(cfg.paths.data_dir, "edgar_8k")
    if filings is None:
        raise FileNotFoundError("edgar_8k dataset is missing")
    return filings


def meter_from(cfg: Config) -> CostMeter:
    c = cfg.control
    return CostMeter(
        c.cost_cap_usd, c.input_usd_per_mtok, c.output_usd_per_mtok,
        c.cache_write_multiplier, c.cache_read_multiplier,
    )


def _charge(meter: CostMeter, backend: CachedBackend, seen: list[int]) -> None:
    """Charge only tokens from new calls since the last charge. Disk-cache hits are free."""
    now = [backend.fresh_input_tokens, backend.fresh_output_tokens,
           backend.fresh_cache_write_tokens, backend.fresh_cache_read_tokens]
    seen += [0] * (len(now) - len(seen))
    meter.add(*(a - b for a, b in zip(now, seen, strict=True)))
    seen[:] = now


def score_events(
    events: pl.DataFrame, filings: pl.DataFrame, backend: CachedBackend, cfg: Config
) -> pl.DataFrame:
    """Phase 4. Every event yields a row: failures and events with no document stay, as nulls."""
    breaker = SchemaBreaker(
        cfg.control.schema_failure_threshold, cfg.control.schema_failure_min_events,
    )
    meter, seen = meter_from(cfg), [0, 0]
    rows = []
    for event in events.to_dicts():
        row = {"symbol": event["symbol"], "accession": event["accession"], "status": "no_document",
               "score": None, "confidence": None, "guidance_change": None, "rationale": None,
               "prompt_hash": None, "model": backend.model, "truncated": None}
        releases = retrieve_releases(filings, event)
        if releases is not None:
            doc = build_document(event, *releases, cfg.analyst.max_document_chars)
            run = score_document(doc.text, backend)
            _charge(meter, backend, seen)
            breaker.record(run.output is not None)
            row.update(prompt_hash=run.prompt_hash, truncated=doc.truncated, status="failed")
            if run.output is not None:
                row.update(
                    status="ok", score=run.output.score, confidence=run.output.confidence,
                    guidance_change=run.output.guidance_change, rationale=run.output.rationale,
                )
        rows.append(row)
    return pl.DataFrame(rows, schema_overrides={
        "score": pl.Float64, "confidence": pl.Float64, "guidance_change": pl.String,
        "rationale": pl.String, "prompt_hash": pl.String, "truncated": pl.Boolean,
    })


def _figures(event: dict, prior: dict | None) -> tuple[Figure, ...]:
    if prior is None:
        return ()
    pairs = [(event["revenue_actual"], prior["revenue_actual"]),
             (event["eps_actual"], prior["eps_actual"])]
    return tuple(Figure(c, p) for c, p in pairs if c and p)


def _documents(
    event: dict, prior_event: dict | None, filings: pl.DataFrame, meta: MaskMeta, cfg: Config
) -> tuple[str | None, str | None, CounterfactualMeta | None]:
    """Masked and counterfactual documents. A probe that cannot be built returns None."""
    releases = retrieve_releases(filings, event)
    if releases is None:
        return None, None, None
    current, prior = releases
    max_chars = cfg.analyst.max_document_chars
    meta = MaskMeta(meta.ticker, meta.names, meta.products, meta.executives,
                    _figures(event, prior_event))
    masked_doc = mask(build_document(event, current, prior, max_chars).text, meta)
    cf_meta = None
    cf_doc = None
    needed = ("eps_actual", "eps_estimated", "revenue_actual", "revenue_estimated")
    if all(event[k] is not None for k in needed):
        cf_meta = CounterfactualMeta(*(event[k] for k in needed))
        try:
            cf_doc = build_document(
                event, counterfactual(current, cf_meta, Flip()), prior, max_chars
            ).text
        except CounterfactualError:
            cf_doc = None
    return masked_doc, cf_doc, cf_meta


def audit_events(
    scored: pl.DataFrame,
    filings: pl.DataFrame,
    backend: CachedBackend,
    cfg: Config,
    mask_meta_path: Path,
    companies: dict[str, str],
) -> pl.DataFrame:
    """Phase 5 probes for each scored event. Returns one row per event."""
    shift = float(require_set(cfg.auditor.masking_shift, "auditor.masking_shift"))
    meter, seen = meter_from(cfg), [0, 0]
    rows = []
    previous: dict[str, dict] = {}
    for event in scored.sort("decision_ts").to_dicts():
        symbol = event["symbol"]
        meta = load_mask_meta(mask_meta_path, symbol)
        masked_doc, cf_doc, cf_meta = _documents(event, previous.get(symbol), filings, meta, cfg)
        previous[symbol] = event
        result = audit_event(
            backend=backend, company=companies[symbol], fiscal_period=event["fiscal_period"],
            fiscal_year=event["fiscal_year"], score=event["score"],
            ret_reaction=event["ret_reaction"], masked_document=masked_doc,
            counterfactual_document=cf_doc, counterfactual_meta=cf_meta, masking_shift=shift,
        )
        _charge(meter, backend, seen)
        rows.append({
            "symbol": symbol, "accession": event["accession"], "recall": result.recall,
            "masked_score": result.masked_score,
            "counterfactual_score": result.counterfactual_score,
            "contamination_score": result.contamination_score,
            "failed_probes": result.failed_probes,
            "token_probability_status": result.token_probability_status,
        })
    return pl.DataFrame(rows, schema_overrides={
        "recall": pl.String, "masked_score": pl.Float64, "counterfactual_score": pl.Float64,
        "contamination_score": pl.Float64,
    })


def fit_gate(audited: pl.DataFrame, cfg: Config, out: Path) -> Thresholds:
    """Fit m_contam thresholds on calibration_window rows only and save them."""
    scores = in_window(audited, cfg)["contamination_score"].drop_nulls().to_list()
    thresholds = fit_thresholds(
        scores,
        float(require_set(cfg.auditor.reduce_quantile, "auditor.reduce_quantile")),
        float(require_set(cfg.auditor.reject_quantile, "auditor.reject_quantile")),
    )
    save_thresholds(thresholds, out)
    return thresholds


def fit_risk(audited: pl.DataFrame, cfg: Config) -> tuple[float, RiskParams]:
    """Residual scale and band from calibration rows only. Returns (scale, params)."""
    residuals = [abs(v) for v in in_window(audited, cfg)["residual"].drop_nulls().to_list()]
    scale = quantile(residuals, float(require_set(cfg.risk.scale_quantile, "risk.scale_quantile")))
    if scale == 0:
        raise ValueError("residual scale is zero on the calibration window")
    scaled = [min(1.0, r / scale) for r in residuals]
    return scale, RiskParams(
        target_vol=float(require_set(cfg.risk.target_vol, "risk.target_vol")),
        band=quantile(scaled, float(require_set(cfg.risk.band_quantile, "risk.band_quantile"))),
        mixed_band_multiplier=float(
            require_set(cfg.risk.mixed_band_multiplier, "risk.mixed_band_multiplier")
        ),
        halve_multiplier=cfg.risk.halve_multiplier,
    )


def size_event(event: dict, scale: float, thresholds: Thresholds, params: RiskParams) -> Position:
    """One position. Flags from `event_flags` and surprises must exist, or the size is zero."""
    needed = (event.get("non_recurring"), event.get("macro_same_day"), event["guidance_change"],
              event["eps_actual"], event["eps_estimated"], event["revenue_actual"],
              event["revenue_estimated"])
    residual, contam = event["residual"], event["contamination_score"]
    decision_ts: datetime = event["decision_ts"]
    if any(v is None for v in needed) or residual is None:
        return size_position(
            symbol=event["symbol"], decision_ts=decision_ts, scenario="unclassified", s=None,
            ewma_vol=event["ewma_vol"], m_contam=None, params=params,
        )
    scenario = classify_scenario(
        guidance=event["guidance_change"],
        eps_surprise=event["eps_actual"] - event["eps_estimated"],
        revenue_surprise=event["revenue_actual"] - event["revenue_estimated"],
        non_recurring=event["non_recurring"], macro_same_day=event["macro_same_day"],
    )
    return size_position(
        symbol=event["symbol"], decision_ts=decision_ts, scenario=scenario,
        s=scale_residual(residual, scale), ewma_vol=event["ewma_vol"],
        m_contam=None if contam is None else m_contam(contam, thresholds), params=params,
    )


def residualize(scored: pl.DataFrame, cfg: Config) -> pl.DataFrame:
    """Fit on calibration rows, apply to all. Rule 9: nothing outside the window enters the fit."""
    model = fit_residual_model(in_window(scored, cfg).filter(pl.col("score").is_not_null()))
    return add_residuals(scored, model)

