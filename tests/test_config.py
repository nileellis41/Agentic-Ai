from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from tc.config import MissingSecretError, load_config, require_env, startup
from tests.conftest import ROOT

CONFIG = ROOT / "config" / "config.yaml"


def test_config_values_match_process_map() -> None:
    cfg = load_config(CONFIG)
    assert cfg.holdout_year == 2025
    assert cfg.ewma.lambda_ == 0.94 and cfg.ewma.window_days == 60
    assert cfg.coverage_window_days == 30
    assert (cfg.costs_bp.large_cap, cfg.costs_bp.below_median_cap) == (5, 10)
    assert cfg.edgar.max_rps <= 9


def test_missing_key_is_an_error(tmp_path: Path) -> None:
    raw = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    del raw["holdout_year"]
    path = tmp_path / "c.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(path)


def test_edgar_rate_above_nine_rejected(tmp_path: Path) -> None:
    raw = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    raw["edgar"]["max_rps"] = 10
    path = tmp_path / "c.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(path)


def test_startup_fails_without_edgar_user_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EDGAR_USER_AGENT", raising=False)
    with pytest.raises(MissingSecretError, match="EDGAR_USER_AGENT"):
        startup(CONFIG)


def test_require_env_lists_all_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EDGAR_USER_AGENT", raising=False)
    monkeypatch.delenv("FMP_API_KEY", raising=False)
    with pytest.raises(MissingSecretError, match="EDGAR_USER_AGENT, FMP_API_KEY"):
        require_env("EDGAR_USER_AGENT", "FMP_API_KEY")


def test_user_agent_needs_email(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDGAR_USER_AGENT", "just a name")
    with pytest.raises(MissingSecretError, match="email"):
        require_env("EDGAR_USER_AGENT")


# Nile 2026-12-07: instead of a fixed date range, check that no 2025-dated input is read.
SEALED_INPUTS = {  # v2 input tables -> their release / decision date columns (filing-date basis)
    "data/parquet/text_features/periodic_filings.parquet": ("filing_date", "acceptance_et"),
    "data/parquet/text_features/trading_days.parquet": ("date",),
    "data/parquet/event_classifier/trigger_8k.parquet": ("filing_date", "acceptance_et"),
}


def test_holdout_year_is_the_registers_sealed_year() -> None:
    from tests.conftest import SHIPPED_REGISTER
    reg = yaml.safe_load(SHIPPED_REGISTER.read_text(encoding="utf-8"))
    assert reg["evaluation"]["sealed_year"]["value"] == load_config(CONFIG).holdout_year


@pytest.mark.parametrize("rel", sorted(SEALED_INPUTS))
def test_no_sealed_year_input_is_read(rel: str) -> None:
    import polars as pl
    path = ROOT / rel
    if not path.exists():
        pytest.skip(f"{rel} not built on this machine")
    sealed = load_config(CONFIG).holdout_year
    cols = SEALED_INPUTS[rel]
    df = pl.read_parquet(path, columns=list(cols))
    assert all(not (df[c].dt.year() == sealed).any() for c in cols)
