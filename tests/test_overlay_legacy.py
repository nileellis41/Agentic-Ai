"""Overlay v1 (legacy since LLM role v2): weekly and pre/post-earnings decisions are off unless
--legacy-v1 is given; the frozen v1 code is untouched."""

from __future__ import annotations

import hashlib
import importlib.util
import json

from tests.conftest import ROOT


def _run_overlay():  # noqa: ANN202
    spec = importlib.util.spec_from_file_location("run_overlay", ROOT / "scripts/run_overlay.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_v1_weekly_and_earnings_triggers_are_off_by_default() -> None:
    m = _run_overlay()
    rows = [{"kind": k} for k in ("filing", "weekly", "pre_earnings", "post_earnings")]
    assert [r["kind"] for r in m.drop_legacy(rows, False)] == ["filing"]
    assert m.drop_legacy(rows, True) == rows


def test_frozen_v1_code_unchanged() -> None:
    frozen = json.loads((ROOT / "reports/portfolio/frozen_C.json").read_text(encoding="utf-8"))
    # moved to tc.portfolio.legacy on 2026-12-08 (Nile); the freeze names the old path
    path, frozen_as = "src/tc/portfolio/legacy/overlay.py", "src/tc/portfolio/overlay.py"
    assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == frozen["hashes"][frozen_as]
