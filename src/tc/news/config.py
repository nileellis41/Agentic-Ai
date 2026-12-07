"""News-arm config: its own YAML, strict, no defaults (rule 6). Shared settings stay in the
main config, which this file names."""

from __future__ import annotations

from datetime import date, time
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from tc.config import Config, load_config


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class NewsSource(_Strict):
    base_url: str
    api_version: str
    page_limit: int
    include_content: bool
    fetch_start: date
    window_months: int
    timeout_s: float
    max_retries: int
    max_rps: float
    symbol_aliases: dict[str, list[str]]
    cik_overrides: dict[str, int]


class BarsSettings(_Strict):
    timeframe: str
    adjustment: str
    fetch_start: date


class PanelSettings(_Strict):
    start: date
    decision_time_et: time
    max_symbols_per_story: int
    earnings_exclusion: tuple[int, int]
    max_calendar_gap_days: int
    primary_return: Literal["ret_oc_xs", "ret_next_xs"]
    sources: list[str]
    sensitivity_sources: list[str]
    drop_symbols: list[str]

    @model_validator(mode="after")
    def _window(self) -> PanelSettings:
        lo, hi = self.earnings_exclusion
        if lo > 0 or hi < 0:
            raise ValueError("earnings_exclusion must contain 0")
        if self.decision_time_et >= time(9, 30):
            raise ValueError("decision_time_et must be before the 09:30 open")
        return self


class LlmSettings(_Strict):
    model_config_path: Path
    cost_cap_usd: float
    max_headlines_per_call: int
    max_chars_per_story: int
    include_dates: bool


class EvalSettings(_Strict):
    min_names_per_day: int
    periods: dict[str, tuple[int, int]]


class PortfolioSettings(_Strict):
    start_equity_usd: float
    vol_min_obs: int
    max_name_weight: float
    max_gross: float
    target_annual_vol: float
    drawdown_brake: float
    brake_factor: float
    min_names_per_day: int
    cost_bp_side_stock: float
    cost_bp_side_hedge: float
    fit_signals: list[Literal["sentiment", "sent_x_mat"]]
    fit_thresholds: list[float]


class NewsArmConfig(_Strict):
    main_config: Path
    news: NewsSource
    bars: BarsSettings
    panel: PanelSettings
    llm: LlmSettings
    eval: EvalSettings
    portfolio: PortfolioSettings


def load_news_config(path: Path) -> tuple[NewsArmConfig, Config]:
    with path.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    raw["llm"]["model_config_path"] = raw["llm"].pop("model_config")
    news = NewsArmConfig.model_validate(raw)
    return news, load_config(news.main_config)
