"""RETIRED from agents v2 (Nile 2026-12-08): books that run outside the LangGraph graph, kept
for reproduction only, excluded from v2 and from the spec compliance check.

- alloc: held books F (multi-factor equity) and M (multi-asset risk parity), versions A/B.
- enhanced: the V1 enhanced index (its composite score is still read as the V1 control of the
  text_features incremental IC, evaluation.incremental_ic_controls).
- overlay: the v1 LLM overlay.
Their freeze records (reports/portfolio/frozen_*.json) name the files' old paths, so a rerun
needs a new freeze.
"""

# The three files are byte-identical to their frozen versions, so their own imports still name
# the old modules (tc.portfolio.alloc, tc.portfolio.enhanced): alias them here.
import importlib as _importlib
import sys as _sys

_sys.modules["tc.portfolio.alloc"] = _importlib.import_module("tc.portfolio.legacy.alloc")
_sys.modules["tc.portfolio.enhanced"] = _importlib.import_module("tc.portfolio.legacy.enhanced")
