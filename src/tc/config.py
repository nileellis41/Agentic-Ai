"""Config and secrets. No field has a default: a missing key is an error (CLAUDE.md rule 6)."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

REQUIRED_ENV: tuple[str, ...] = ("EDGAR_USER_AGENT",)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DateRange(_Strict):
    start: date
    end: date

    @model_validator(mode="after")
    def _ordered(self) -> DateRange:
        if self.start > self.end:
            raise ValueError(f"start {self.start} is after end {self.end}")
        return self


class CostsBp(_Strict):
    large_cap: float
    below_median_cap: float


class Ewma(_Strict):
    lambda_: float = Field(alias="lambda")
    window_days: int


class Universe(_Strict):
    symbols: list[str] = Field(min_length=1)
    benchmark: str


class FmpConfig(_Strict):
    base_url: str
    api_version: str
    timeout_s: float
    max_retries: int
    max_rps: float


class EdgarConfig(_Strict):
    api_version: str
    timeout_s: float
    max_retries: int
    max_rps: float = Field(le=9)
    earnings_item: str
    forms: list[str]
    press_release_types: list[str]


class Paths(_Strict):
    data_dir: Path
    cache_dir: Path
    reports_dir: Path


class IndexChange(_Strict):
    symbol: str
    change: Literal["added", "removed"]
    date: date


class ChecksConfig(_Strict):
    seed: int
    consensus_min_share: float
    edgar_match_sample: int
    edgar_match_max_trading_days: int
    edgar_match_min_share: float
    edgar_match_search_days: int
    index_change_tolerance_days: int
    known_index_changes_verified: bool
    known_index_changes: list[IndexChange]


Provider = Literal["anthropic", "openai_compat"]


class AgenticAnalystConfig(_Strict):
    """H9 arm. A null endpoint or model blocks a run; there is no fallback model."""

    base_url: str | None
    provider: Provider
    model: str | None
    model_revision: str | None  # commit, weights hash or API version; a name alone pins nothing
    api_version: str | None  # the Anthropic version header; null for OpenAI-style endpoints
    seed: int
    max_output_tokens: int
    timeout_s: float
    sample_events: int
    stability_events: int
    max_steps: int
    max_tool_calls: int
    max_input_tokens_per_event: int
    tool_max_chars: int
    tool_max_rows: int
    # Anthropic prompt caching: each step re-reads the earlier turns at the cache-read price.
    # It does not change outputs, so it is not part of the cache pin.
    prompt_cache: bool
    # OpenAI-style hosted endpoints (OpenRouter, added 2026-11-11): the env var holding the key,
    # and one provider at one quantization with fallbacks off. Unused for Anthropic.
    api_key_env: str | None = None
    route_provider: str | None = None
    route_quantization: str | None = None

    @model_validator(mode="after")
    def _final_reply_fits(self) -> AgenticAnalystConfig:
        # every tool call, one schema retry, and the final reply each take a step
        if self.max_steps < self.max_tool_calls + 2:
            raise ValueError("max_steps must be at least max_tool_calls + 2")
        return self


class InvestigatorConfig(_Strict):
    """Digest-first agent variant; model and backend come from agentic_analyst."""

    max_steps: int = Field(ge=3)  # digest + tool calls + final, plus room for one correction
    max_tool_calls: int = Field(ge=1)
    min_tool_calls: int = Field(ge=0)  # tool calls required before the final
    max_corrections: int = Field(ge=0)  # bad replies sent back before the run fails
    max_input_tokens_per_event: int = Field(gt=0)


class AnalystConfig(_Strict):
    """Null endpoint or model blocks the run; there is no fallback model."""

    base_url: str | None
    provider: Provider
    model: str | None
    model_revision: str | None  # commit, weights hash or API version; a name alone pins nothing
    api_version: str | None  # the Anthropic version header; null for OpenAI-style endpoints
    seed: int
    max_output_tokens: int
    timeout_s: float
    max_document_chars: int
    smoke_events: int
    prompt_cache: bool  # see AgenticAnalystConfig.prompt_cache


class ControlConfig(_Strict):
    """Null prices block any LLM run instead of assuming the calls are free."""

    cost_cap_usd: float
    input_usd_per_mtok: float | None
    output_usd_per_mtok: float | None
    # Prompt-cache prices as multiples of the input price (Anthropic: 5-minute write, read).
    cache_write_multiplier: float = Field(ge=1)
    cache_read_multiplier: float = Field(gt=0, le=1)
    schema_failure_threshold: float
    schema_failure_min_events: int


class FullEvidenceConfig(_Strict):
    """The all-tools variant: code calls every tool with these fixed windows, then one scoring call.

    Windows are set before results. The masked variant uses the masked tools, which take
    relative offsets only, so it cannot be given dates.
    """

    history_days: int = Field(gt=0)  # earnings_history and list_releases look back this far
    return_days: int = Field(gt=0)  # return_history, calendar days
    masked_quarters: int = Field(ge=1, le=12)  # past_surprises
    masked_recent_days: int = Field(ge=1, le=250)  # recent_returns, trading days


class AuditorConfig(_Strict):
    """Unset values block the Auditor. Set them before results, not from them (rule 9)."""

    masking_shift: float | None
    reduce_quantile: float | None
    reject_quantile: float | None
    recall_chance: float
    cutoff_margin: float | None
    cutoff_min_answered: int | None
    bootstrap_resamples: int
    seed: int


class RiskConfig(_Strict):
    """Unset values block sizing. `band_quantile` and `scale_quantile` fit on calibration only."""

    target_vol: float | None
    band_quantile: float | None
    scale_quantile: float | None
    mixed_band_multiplier: float | None
    halve_multiplier: float


class BacktestSettings(_Strict):
    position_unit: float | None
    per_name_cap: float


class LiveConfig(_Strict):
    """Live scoring window (proposal: Nov 4 to Dec 11, 2026)."""

    start: date
    end: date
    members_file: Path  # fja05680/sp500 daily snapshots; the latest row is the live universe
    lookback_days: int = Field(ge=1)
    holidays: list[date]  # NYSE full closures in the window
    early_closes: list[date]  # NYSE 13:00 closes in the window


class DayRange(_Strict):
    min: int = Field(gt=0)
    max: int = Field(gt=0)


class FinancialTags(_Strict):
    """us-gaap tags per concept, in priority order."""

    revenue: list[str] = Field(min_length=1)
    operating_income: list[str] = Field(min_length=1)
    inventory: list[str] = Field(min_length=1)
    receivables: list[str] = Field(min_length=1)
    loans: list[str] = Field(min_length=1)
    deposits: list[str] = Field(min_length=1)
    net_interest_income: list[str] = Field(min_length=1)
    provision: list[str] = Field(min_length=1)
    deferred_revenue: list[str] = Field(min_length=1)
    customer_deposits: list[str] = Field(min_length=1)
    backlog: list[str] = Field(min_length=1)
    gross_profit: list[str] = Field(min_length=1)
    cost_of_revenue: list[str] = Field(min_length=1)

    def all_tags(self) -> list[str]:
        seen: dict[str, None] = {}
        for tags in self.model_dump().values():
            seen.update(dict.fromkeys(tags))
        return list(seen)


KpiName = Literal[
    "rev_growth", "margin_chg", "inv_vs_sales", "rec_vs_sales", "deferred_rev_growth",
    "customer_deposit_growth", "backlog_growth", "loan_growth", "dep_growth", "nii_growth",
    "prov_chg", "gross_margin_trend",
]


class KpiSpec(_Strict):
    sign: Literal[1, -1]
    why: str = Field(min_length=1)


class Industry(_Strict):
    name: str
    anchor: Literal["revenue", "net_interest_income"]
    sic: list[tuple[int, int]] = Field(min_length=1)  # inclusive ranges
    kpis: list[KpiName] = Field(min_length=1)

    def matches(self, code: int) -> bool:
        return any(lo <= code <= hi for lo, hi in self.sic)


class FinancialsConfig(_Strict):
    """Quant arm v2 inputs: EDGAR XBRL facts as filed, industry KPIs, signed composite."""

    forms: list[str] = Field(min_length=1)
    quarter_days: DayRange
    year_days: DayRange
    yoy_tolerance_days: int = Field(ge=0)
    max_lag_days: int = Field(gt=0)
    feature_clip: float = Field(gt=0)
    min_kpis: int = Field(ge=1)
    min_z_obs: int = Field(ge=2)
    z_clip: float = Field(gt=0)
    tags: FinancialTags
    kpis: dict[KpiName, KpiSpec]
    v3_extra_kpis: list[KpiName]
    industries: list[Industry] = Field(min_length=1)

    @model_validator(mode="after")
    def _kpis_defined(self) -> FinancialsConfig:
        names = [i.name for i in self.industries]
        if len(set(names)) != len(names):
            raise ValueError("industry names must be unique")
        missing = set(self.v3_extra_kpis) - set(self.kpis)
        if missing:
            raise ValueError(f"v3_extra_kpis without a sign: {sorted(missing)}")
        for ind in self.industries:
            undefined = set(ind.kpis) - set(self.kpis)
            if undefined:
                raise ValueError(f"industry {ind.name}: KPIs without a sign: {sorted(undefined)}")
        return self

    def kpis_for(self, industry: Industry, version: str) -> list[str]:
        """v2: the industry's KPIs. v3: plus `v3_extra_kpis` for revenue-anchored industries."""
        extra = self.v3_extra_kpis if version == "v3" and industry.anchor == "revenue" else []
        return [*industry.kpis, *(k for k in extra if k not in industry.kpis)]

    def industry_for(self, sic: int) -> Industry | None:
        """First match wins; None if no range covers the code (recorded, never guessed)."""
        return next((i for i in self.industries if i.matches(sic)), None)


class AnalystGradesConfig(_Strict):
    window_days: int = Field(gt=0)  # rating actions counted in this many days before release


class QuantV4Config(_Strict):
    """Set 2026-11-09, before any v4 result."""

    ridge_lambdas: list[float] = Field(min_length=1)  # picked by leave-one-year-out in window
    prior_surprise_max_days: int = Field(gt=0)  # previous release must be this recent
    bootstrap_resamples: int = Field(ge=100)  # IC confidence intervals in the report
    seed: int


class PortfolioConfig(_Strict):
    """Confident-only portfolio rules, set before results (2026-11-10)."""

    agent_min_abs_score: float = Field(gt=0, le=1)
    agent_min_confidence: float = Field(ge=0, le=1)
    quant_tail_quantile: float = Field(gt=0, lt=0.5)
    primary_hold_days: int = Field(ge=0)
    hold_days: list[int] = Field(min_length=1)


class TradeOptConfig(_Strict):
    """Trade optimization rules, set before results (2026-11-11). Each runs once."""

    baseline_hold_days: int = Field(ge=0)
    long_hold_days: int = Field(ge=1)
    underreaction_max_z: float
    ah_latency_minutes: int = Field(ge=0)
    ah_latency_schedule: list[int] = Field(min_length=1)
    ah_extra_cost_bp: float = Field(ge=0)
    delayed_entry_minutes: int = Field(ge=0)
    stop_sigma: float = Field(gt=0)
    target_sigma: float = Field(gt=0)
    trail_sigma: float = Field(gt=0)
    hedge_cost_bp: float = Field(ge=0)
    size_target_daily_vol: float = Field(gt=0)
    size_ref_conviction: float = Field(gt=0)
    bootstrap_reps: int = Field(ge=100)
    bootstrap_seed: int


class AlpacaConfig(_Strict):
    base_url: str
    api_version: str
    feed: str
    timeframe: str
    adjustment: str
    timeout_s: float
    max_retries: int
    max_rps: float


class UnsetConfigError(RuntimeError):
    pass


def require_set(value: float | int | str | None, name: str) -> float | int | str:
    """A null research parameter stops the run by name; it is never given a default (rule 6)."""
    if value is None:
        raise UnsetConfigError(f"{name} is null in config; set it before this step")
    return value


class Config(_Strict):
    date_range: DateRange
    lookback_start: date
    holdout_year: int
    calibration_window: DateRange | None
    costs_bp: CostsBp
    ewma: Ewma
    coverage_window_days: int
    universe: Universe
    fmp: FmpConfig
    edgar: EdgarConfig
    paths: Paths
    checks: ChecksConfig
    agentic_analyst: AgenticAnalystConfig
    full_evidence: FullEvidenceConfig
    investigator: InvestigatorConfig
    analyst: AnalystConfig
    control: ControlConfig
    auditor: AuditorConfig
    risk: RiskConfig
    backtest: BacktestSettings
    live: LiveConfig
    financials: FinancialsConfig
    analyst_grades: AnalystGradesConfig
    quant_v4: QuantV4Config
    portfolio: PortfolioConfig
    trade_opt: TradeOptConfig
    alpaca: AlpacaConfig

    @model_validator(mode="after")
    def _lookback_first(self) -> Config:
        if self.lookback_start > self.date_range.start:
            raise ValueError("lookback_start must not be after date_range.start")
        return self


def load_config(path: Path) -> Config:
    """Parse and validate the YAML config."""
    with path.open(encoding="utf-8") as f:
        return Config.model_validate(yaml.safe_load(f))


class MissingSecretError(RuntimeError):
    pass


def require_env(*names: str) -> dict[str, str]:
    """Return the named env vars, raising once with every missing name."""
    missing = [n for n in names if not os.environ.get(n, "").strip()]
    if missing:
        raise MissingSecretError(
            f"Missing required env vars: {', '.join(missing)}. "
            "Set them in .env and run with `uv run --env-file .env ...`."
        )
    values = {n: os.environ[n].strip() for n in names}
    ua = values.get("EDGAR_USER_AGENT")
    if ua is not None and "@" not in ua:
        raise MissingSecretError("EDGAR_USER_AGENT must contain a name and an email address")
    return values


def startup(config_path: Path, *extra_env: str) -> tuple[Config, dict[str, str]]:
    """Script entry: load config and fail fast on missing secrets (CLAUDE.md rule 5)."""
    secrets = require_env(*REQUIRED_ENV, *extra_env)
    return load_config(config_path), secrets
