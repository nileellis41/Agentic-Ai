"""Export the macro inputs of the LLM overlay (docs/overlay_prereg.md) from the macro dashboard.

Run with the MACRO DASHBOARD's interpreter, from its folder (it imports that project's `src`):

    cd "C:/dev/NYU/Q2/macro engine/macro_dashboard"
    .venv/Scripts/python.exe "C:/dev/NYU/VIP/Agentic Ai/scripts/export_macro_overlay.py" \
        --out "C:/dev/NYU/VIP/Agentic Ai/data/reference/macro_overlay"

Writes:
- regime_weekly.parquet: the point-in-time regime (growth, inflation, quadrant label) at the close
  of every Friday (or the week's last weekday) in 2023, 2024 and 2026. Each point uses only data
  released by the end of that ET day. No 2025 date is computed (rule 2).
- vix_daily.parquet: VIX close (FRED VIXCLS as known at each day; 2025 rows dropped).
- fed_docs.parquet: FOMC statements, minutes, press conferences and Fed speeches released in 2022,
  2023, 2024 or 2026 (release time in UTC, text joined from paragraphs). 2025 releases dropped.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path.cwd()))

from src.engine.central_bank import regime_point  # noqa: E402
from src.engine.data import Data  # noqa: E402

YEARS = (2023, 2024, 2026)
SEALED = 2025
TEXT_DIR = Path("data/text/fomc")


def weeks() -> list[pd.Timestamp]:
    days = pd.bdate_range("2023-01-01", "2026-11-30")
    days = days[days.year.isin(YEARS)]
    s = pd.Series(days, index=days)
    return list(s.groupby([days.isocalendar().year, days.isocalendar().week]).max())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    d = Data()

    rows = []
    for t in weeks():
        try:
            p = regime_point(d, t)
            rows.append({"date": t.date(), "label": p["label"], "growth": p["growth"],
                         "inflation": p["inflation"], "core_pce_6m": p["core_pce_6m"],
                         "breakeven": p["breakeven"], "missing": "; ".join(p["missing"])})
        except Exception as e:  # noqa: BLE001  an unavailable point is recorded, never filled
            rows.append({"date": t.date(), "label": None, "missing": f"unavailable: {e}"})
    pd.DataFrame(rows).to_parquet(out / "regime_weekly.parquet", index=False)

    vix = d.s("VIXCLS").rename("vix").reset_index()
    vix.columns = ["date", "vix"]
    vix = vix[pd.to_datetime(vix["date"]).dt.year != SEALED]
    vix["date"] = pd.to_datetime(vix["date"]).dt.date
    vix.to_parquet(out / "vix_daily.parquet", index=False)

    docs = pd.read_parquet(TEXT_DIR / "documents.parquet")
    paras = pd.read_parquet(TEXT_DIR / "paragraphs.parquet")
    docs = docs[docs["release_ts_utc"].notna()]
    docs = docs[docs["release_ts_utc"].dt.year.isin((2022, *YEARS))]
    docs = docs[docs["doc_type"].isin(["statement", "minutes", "presconf", "speech"])]
    text = (paras.sort_values(["doc_id", "seq"]).groupby("doc_id")["text"]
            .agg(lambda x: "\n\n".join(x)).rename("text"))
    docs = docs.join(text, on="doc_id")
    keep = ["doc_id", "doc_type", "meeting_date", "release_ts_utc", "speaker", "title", "text"]
    docs[keep].to_parquet(out / "fed_docs.parquet", index=False)
    print(f"regime weeks {len(rows)} (unavailable {sum(r['label'] is None for r in rows)}), "
          f"vix days {len(vix)}, fed docs {len(docs)}")


if __name__ == "__main__":
    main()
