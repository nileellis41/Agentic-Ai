"""8-K forecast arm config: its own YAML, strict, no defaults (rule 6)."""

from __future__ import annotations

from datetime import time
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from tc.config import Config, load_config
from tc.screener.config import PayloadSettings, load_screener


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CutoffSettings(_Strict):
    lead_sessions: int = Field(ge=1)
    time_et: time
    max_calendar_gap_days: int = Field(ge=1)
    release_date_source: Literal["actual_edgar_flagged"]


class PriorReleaseSettings(_Strict):
    count: int = Field(ge=1)
    max_chars: int = Field(ge=100)


class FundamentalsSettings(_Strict):
    quarters: int = Field(ge=1)
    metrics: list[str]
    eps_tags: list[str]


class PriceContextSettings(_Strict):
    benchmark: str
    windows_sessions: list[int]
    vol_sessions: int = Field(ge=2)


class ForecastConfig(_Strict):
    main_config: Path
    screener_config: Path
    cutoff: CutoffSettings
    target: Literal["guidance_direction"]
    prior_releases: PriorReleaseSettings
    fundamentals: FundamentalsSettings
    price_context: PriceContextSettings
    macro: Literal["unavailable"]
    consensus: Literal["unavailable"]
    context: PayloadSettings


def load_forecast_config(path: Path) -> tuple[ForecastConfig, Config, dict[str, str]]:
    """(forecast config, main config, symbol -> sector). Metrics must exist in financials.tags."""
    with path.open(encoding="utf-8") as f:
        fc = ForecastConfig.model_validate(yaml.safe_load(f))
    main = load_config(fc.main_config)
    known = type(main.financials.tags).model_fields
    unknown = [m for m in fc.fundamentals.metrics if m not in known]
    if unknown:
        raise ValueError(f"fundamentals.metrics not in financials.tags: {unknown}")
    sectors = load_screener(fc.screener_config).sector_of()
    return fc, main, sectors
