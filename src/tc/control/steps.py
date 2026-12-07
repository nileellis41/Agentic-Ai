"""End-to-end steps for each run state: gates first, then the work, then parquet on disk."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import httpx
import polars as pl

from tc.audit.score import load_thresholds
from tc.config import AgenticAnalystConfig, AnalystConfig, Config, require_env, require_set
from tc.control.gates import require_phase2_confirmed
from tc.control.orchestrator import Step
from tc.control.pipeline import (
    _filings,
    _path,
    audit_events,
    fit_gate,
    fit_risk,
    load_events,
    residualize,
    score_events,
    size_event,
)
from tc.control.router import load_cutoff, tag_period
from tc.control.state import RunState
from tc.data.cache import DiskCache
from tc.data.store import read_dataset, write_parquet
from tc.events.build import build_events, write_events
from tc.llm.backend import AnthropicBackend, CachedBackend, OpenAICompatBackend

SMOKE_START = date(2018, 1, 1)
SMOKE_END = date(2019, 12, 31)
REQUIRED_DATASETS = ("prices", "fmp_earnings", "edgar_8k", "profile")


def build_backend(settings: AnalystConfig | AgenticAnalystConfig, cfg: Config) -> CachedBackend:
    """A cached backend for a configured endpoint. A null endpoint, model or revision raises."""
    base_url = str(require_set(settings.base_url, "base_url"))
    model = str(require_set(settings.model, "model"))
    revision = str(require_set(settings.model_revision, "model_revision"))
    inner: AnthropicBackend | OpenAICompatBackend
    if settings.provider == "anthropic":
        inner = AnthropicBackend(
            httpx.Client(), base_url, model, settings.timeout_s, revision,
            str(require_set(settings.api_version, "api_version")),
            require_env("ANTHROPIC_API_KEY")["ANTHROPIC_API_KEY"], settings.max_output_tokens,
            prompt_cache=settings.prompt_cache,
        )
    else:
        if settings.prompt_cache:
            raise ValueError("prompt_cache is Anthropic-only; set it false for this endpoint")
        key_env = getattr(settings, "api_key_env", None)
        inner = OpenAICompatBackend(
            httpx.Client(), base_url, model, settings.timeout_s, revision, settings.seed,
            settings.max_output_tokens,
            api_key=require_env(key_env)[key_env] if key_env else None,
            route_provider=getattr(settings, "route_provider", None),
            route_quantization=getattr(settings, "route_quantization", None),
        )
    return CachedBackend(inner, DiskCache(cfg.paths.cache_dir), pin=inner.pin)


def select_events(events: pl.DataFrame, *, limit: int | None) -> pl.DataFrame:
    """The smoke set by default: the first `limit` events of 2018 to 2019. None means all events.

    Holdout events never pass: 2025 is scored once, after the freeze, by a separate decision.
    A full run is an explicit choice, because CLAUDE.md stops before any full-universe LLM run.
    """
    unsealed_events = events.filter(~pl.col("holdout"))
    if limit is None:
        return unsealed_events
    return (
        unsealed_events.filter(pl.col("decision_ts").dt.date().is_between(SMOKE_START, SMOKE_END))
        .sort("decision_ts", "symbol")
        .head(limit)
    )


def _companies(cfg: Config) -> dict[str, str]:
    profile = read_dataset(cfg.paths.data_dir, "profile")
    if profile is None:
        raise FileNotFoundError("profile dataset is missing")
    return dict(profile.select("symbol", "company_name").iter_rows())


def _join_flags(df: pl.DataFrame, cfg: Config) -> pl.DataFrame:
    """Add non_recurring and macro_same_day. With no flags file, both stay null: no trade."""
    flags = read_dataset(cfg.paths.data_dir, "event_flags")
    if flags is None:
        return df.with_columns(
            pl.lit(None, dtype=pl.Boolean).alias("non_recurring"),
            pl.lit(None, dtype=pl.Boolean).alias("macro_same_day"),
        )
    return df.join(flags, on=["symbol", "accession"], how="left")


@dataclass(frozen=True)
class StepPaths:
    mask_meta: Path
    cutoffs: Path
    thresholds: Path


def make_steps(
    cfg: Config, backend: CachedBackend, paths: StepPaths, *, limit: int | None
) -> dict[RunState, Step]:
    def ingested() -> None:
        missing = [d for d in REQUIRED_DATASETS if read_dataset(cfg.paths.data_dir, d) is None]
        if missing:
            raise FileNotFoundError(f"ingest has not produced: {missing}")

    def checked() -> None:
        require_phase2_confirmed(cfg.paths.reports_dir / "data_checks.md")

    def events_built() -> None:
        df, _ = build_events(cfg, unseal_holdout=False)
        write_events(df, cfg.paths.data_dir)

    def scored() -> None:
        events = select_events(load_events(cfg), limit=limit)
        write_parquet(score_events(events, _filings(cfg), backend, cfg), _path(cfg, "scores"))

    def audited() -> None:
        cutoff = load_cutoff(paths.cutoffs, backend.model)
        scores = pl.read_parquet(_path(cfg, "scores"))
        events = tag_period(load_events(cfg), cutoff).join(
            scores, on=["symbol", "accession"], how="inner"
        )
        audits = audit_events(
            events, _filings(cfg), backend, cfg, paths.mask_meta, _companies(cfg)
        )
        out = residualize(events, cfg).join(audits, on=["symbol", "accession"], how="left")
        fit_gate(out, cfg, paths.thresholds)
        write_parquet(out, _path(cfg, "audits"))

    def sized() -> None:
        audits = _join_flags(pl.read_parquet(_path(cfg, "audits")), cfg)
        thresholds = load_thresholds(paths.thresholds)
        scale, params = fit_risk(audits, cfg)
        positions = [
            {**size_event(e, scale, thresholds, params).model_dump(), "accession": e["accession"]}
            for e in audits.to_dicts()
        ]
        write_parquet(pl.DataFrame(positions, infer_schema_length=None), _path(cfg, "positions"))

    return {
        RunState.INGESTED: ingested, RunState.CHECKED: checked,
        RunState.EVENTS_BUILT: events_built, RunState.SCORED: scored,
        RunState.AUDITED: audited, RunState.SIZED: sized,
    }
