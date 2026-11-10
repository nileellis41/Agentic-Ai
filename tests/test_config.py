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
    assert (cfg.date_range.start.isoformat(), cfg.date_range.end.isoformat()) == (
        "2015-01-01", "2025-12-31",
    )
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
