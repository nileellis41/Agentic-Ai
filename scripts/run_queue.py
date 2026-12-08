"""Resumable parallel run: presentation items (A vs B, combined book, placebos), then the rule
study (Nile 2026-12-08). See tc.experiments.resumable. Progress: reports/queue/<tag>/main.log,
worker_<pid>.log, status.json.

    uv run python scripts/run_queue.py [--tag substitute] [--workers N]
"""

from __future__ import annotations

import argparse

from tc.experiments.resumable import main

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tag", default="substitute")
    p.add_argument("--workers", type=int)
    p.add_argument("--family-suffix", default="",
                   help="appended to the rule study's trial family (a swap test: _<tag>)")
    a = p.parse_args()
    if a.family_suffix:
        import os

        from tc.experiments.resumable import FAMILY_SUFFIX_ENV
        os.environ[FAMILY_SUFFIX_ENV] = a.family_suffix
    main(a.tag, a.workers)
