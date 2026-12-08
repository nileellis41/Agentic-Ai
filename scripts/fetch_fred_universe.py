"""Fetch the FRED series of the universe sleeves (Nile 2026-12-08, items 5-6): DTB3 (US short
rate), OECD monthly 10Y yields IRLTLT01<cc>M156N and 3-month interbank rates IR3TIB01<cc>M156N
for DE, GB, JP, IT, FR, CA, AU, MX. Writes data/parquet/fred_universe/<id>.parquet. The sealed
year 2025 is never requested.

    uv run --env-file=../.env --env-file=.env python scripts/fetch_fred_universe.py
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl

from tc.config import require_env
from tc.data.cache import DiskCache
from tc.data.fred import FredClient
from tc.eventvol.config import load_event_vol

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "parquet" / "fred_universe"
COUNTRIES = ("DE", "GB", "JP", "IT", "FR", "CA", "AU", "MX")
IDS = ["DTB3", *[f"IRLTLT01{c}M156N" for c in COUNTRIES], *[f"IR3TIB01{c}M156N" for c in COUNTRIES]]
RANGES = ((date(2014, 1, 1), date(2024, 12, 31)), (date(2026, 1, 1), date(2026, 11, 30)))


def main() -> None:
    ev, cfg = load_event_vol(ROOT / "config" / "event_vol.yaml")
    env = require_env("FRED_API_KEY")
    fred = FredClient.build(ev.fred, DiskCache(Path(cfg.paths.cache_dir)), env["FRED_API_KEY"])
    OUT.mkdir(parents=True, exist_ok=True)
    for sid in IDS:
        rows = []
        for a, b in RANGES:
            try:
                rows += fred.series(sid, a, b)
            except Exception as exc:  # noqa: BLE001  a missing series is reported, not filled
                print(f"{sid}: {type(exc).__name__}: {str(exc)[:80]}")
        df = pl.DataFrame(rows, schema={"date": pl.Date, "value": pl.Float64}, orient="row")
        if (df["date"].dt.year() == 2025).any():
            raise RuntimeError(f"{sid}: sealed-year rows returned")
        df.write_parquet(OUT / f"{sid}.parquet")
        print(f"{sid}: {df.height} rows {df['date'].min()}..{df['date'].max()}")


if __name__ == "__main__":
    main()
