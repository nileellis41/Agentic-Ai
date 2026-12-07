"""Event-vol arm config: its own YAML, strict, no defaults (rule 6)."""

from __future__ import annotations

from datetime import date, time
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from tc.config import Config, load_config


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Sample(_Strict):
    options_data_start: date
    start: date
    end: date
    train_years: list[int]
    test_years: list[int]
    market_underlying: str

    @model_validator(mode="after")
    def _order(self) -> Sample:
        if not self.options_data_start <= self.start <= self.end:
            raise ValueError("need options_data_start <= start <= end")
        if set(self.train_years) & set(self.test_years):
            raise ValueError("train and test years overlap")
        return self


class AlpacaOpts(_Strict):
    data_base_url: str
    trading_base_url: str
    api_version: str
    bar_timeframe: str
    stock_feed: str
    timeout_s: float
    max_retries: int
    max_rps: float


class Fred(_Strict):
    base_url: str
    start: date
    vix: str
    rate_1m: str
    rate_3m: str
    timeout_s: float
    max_retries: int
    max_rps: float


class Timing(_Strict):
    amend_days: int
    cluster_days: int
    gap_ratio_min: float
    min_abs_gap: float


class Entry(_Strict):
    window_start: time
    window_end: time


class Exit(_Strict):
    open_bar: time
    close_bar: time
    close_window_start: time
    max_wait_bars: int


class Strikes(_Strict):
    band_pct: float
    max_expiry_days: int
    min_t3_gap_sessions: int


class Liquidity(_Strict):
    min_leg_volume: float
    min_leg_trades: int


class Diffusive(_Strict):
    rv_window_sessions: int
    exclude_event_sessions: int
    min_obs: int


class History(_Strict):
    quarters_short: int
    quarters_long: int
    min_quarters: int


class Trading(_Strict):
    primary_exit: str
    exits: list[str]
    cost_grid: list[float]
    base_cost: float
    min_half_spread: float
    commission_per_contract: float
    premium_per_trade: float
    fit_min_trades: int


class HistRule(_Strict):
    hist_column: str
    k_grid: list[float]
    m_grid: list[float]


class Lgbm(_Strict):
    n_estimators: int
    learning_rate: float
    num_leaves: int
    min_child_samples: int
    subsample: float
    subsample_freq: int
    colsample_bytree: float
    seed: int


class ModelBaseline(_Strict):
    target: str
    numeric_features: list[str]
    logistic_features: list[str]
    upper_grid: list[float]
    lower_grid: list[float]
    logistic_c: float
    lgbm: Lgbm


class Baselines(_Strict):
    hist_rule: HistRule
    model: ModelBaseline


class Policy(_Strict):
    min_score: float
    vix_min: float
    rich_min: float
    exit: str
    allow_naked: bool


class PolicyGrid(_Strict):
    min_score: list[float]
    vix_min: list[float]
    rich_min: list[float]
    exit: list[str]
    allow_naked: list[bool]


class StructuresCfg(_Strict):
    max_entry_stale_min: float
    min_entry_trades: int
    ifly_wings: list[float]
    condor_short: float
    condor_long: float
    strangle: float
    risk_budget: float
    calibration_scale_grid: list[float]
    fit_min_trades: int
    policy_grid: PolicyGrid
    default_policy: Policy


class RunupPolicy(_Strict):
    entry_sessions: int
    hedge: str


class RunupCfg(_Strict):
    entry_sessions: list[int]
    hedges: list[str]
    default_policy: RunupPolicy
    atm_band_pct: float
    max_exit_stale_min: float
    max_split_jump: float
    hedge_cost_bp: float
    premium_per_trade: float
    fit_min_trades: int
    date_check_sessions: int

    @model_validator(mode="after")
    def _check(self) -> RunupCfg:
        if not set(self.hedges) <= {"none", "daily"}:
            raise ValueError("runup.hedges must be none | daily")
        if self.default_policy.entry_sessions not in self.entry_sessions:
            raise ValueError("default entry_sessions must be in the grid")
        return self


class EventVolConfig(_Strict):
    main_config: Path
    sample: Sample
    alpaca: AlpacaOpts
    fred: Fred
    timing: Timing
    entry: Entry
    exit: Exit
    strikes: Strikes
    liquidity: Liquidity
    diffusive: Diffusive
    history: History
    nyse_holidays: list[date]
    sectors: dict[str, list[str]]
    trading: Trading
    baselines: Baselines
    structures: StructuresCfg
    runup: RunupCfg

    def sector_of(self, symbol: str) -> str:
        for name, names in self.sectors.items():
            if symbol in names:
                return name
        raise KeyError(f"{symbol} has no sector in event_vol.yaml")


def load_event_vol(path: Path) -> tuple[EventVolConfig, Config]:
    ev = EventVolConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    cfg = load_config(ev.main_config)
    if any(y == cfg.holdout_year for y in ev.sample.train_years + ev.sample.test_years):
        raise ValueError("the holdout year cannot be a train or test year")
    return ev, cfg
