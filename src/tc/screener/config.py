"""Screener-arm config: its own YAML, strict, no defaults (rule 6)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, model_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Stage1Settings(_Strict):
    ema_fast: int
    sma: tuple[int, int, int]
    sma_slope_days: int
    liq_days: int
    min_avg_dollar_volume: float
    min_avg_share_volume: float
    institutional_ownership: Literal["unavailable"]
    atr_long: int
    atr_short: int
    atr_pct_min: float
    atr_pct_max: float
    vcp_tight_ratio: float
    rs_short_days: int
    rs_long_days: int
    min_rs_percentile: float
    range_days: int
    max_below_52w_high: float
    min_above_52w_low: float
    updown_days: int
    min_updown_ratio: float
    pocket_pivot_lookback: int
    pocket_pivot_window: int
    min_eps_yoy: float
    min_rev_yoy: float
    max_fundamental_age_days: int
    eps_tags: list[str]
    shares_tags: list[str]
    min_market_cap: float
    min_trading_days_to_earnings: int
    expected_earnings_lag_days: int
    extension_ref_sma: int

    @model_validator(mode="after")
    def _order(self) -> Stage1Settings:
        if not (self.ema_fast < self.sma[0] < self.sma[1] < self.sma[2]):
            raise ValueError("ema_fast < sma[0] < sma[1] < sma[2] required")
        if self.atr_short >= self.atr_long:
            raise ValueError("atr_short must be below atr_long")
        return self


class PayloadSettings(_Strict):
    headline_lookback_days: int
    max_headlines: int
    max_chars_per_story: int
    release_max_age_days: int
    release_max_chars: int
    filings_lookback_days: int
    grades_lookback_days: int
    offering_forms: list[str]
    item_names: dict[str, str]


class DeterminatorSettings(_Strict):
    prompt_version: str
    weights: dict[str, float]
    approve_min_score: float
    watchlist_min_score: float
    min_category_score: int

    @model_validator(mode="after")
    def _weights(self) -> DeterminatorSettings:
        if abs(sum(self.weights.values()) - 1.0) > 1e-9:
            raise ValueError("determinator weights must sum to 1")
        return self


class ScreenerConfig(_Strict):
    news_config: Path
    stage1: Stage1Settings
    payload: PayloadSettings
    determinator: DeterminatorSettings
    sectors: dict[str, list[str]]

    def sector_of(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for sector, names in self.sectors.items():
            for n in names:
                if n in out:
                    raise ValueError(f"{n} is in two sectors")
                out[n] = sector
        return out


def load_screener(path: Path) -> ScreenerConfig:
    with path.open(encoding="utf-8") as f:
        return ScreenerConfig.model_validate(yaml.safe_load(f))
