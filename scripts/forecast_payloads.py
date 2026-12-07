"""Build 8-K forecast payloads from local data and report coverage. No LLM, no returns read.

    uv run python scripts/forecast_payloads.py --years 2016 2017 2018 2019

Events: item 2.02 8-Ks (`news_earnings_hist`) for the universe. Press-release text exists
locally only for the 13 names in `edgar_8k`; other names' prior releases are counted as
missing text (fetching EX-99.1 for them is a separate, cached EDGAR step). Stories come from
the news arm's assigned Benzinga set (roundups already dropped). Writes
data/parquet/forecast_payloads/payloads.parquet and reports/forecast_8k/payload_checks.md."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import polars as pl

from tc.data.store import read_dataset, write_parquet
from tc.forecast.config import load_forecast_config
from tc.forecast.cutoff import forecast_cutoff
from tc.forecast.payload import ForecastInputs, build_forecast_payload

CONFIG = Path("config/forecast_8k.yaml")


def load_inputs(root: Path, names: list[str], bench: str) -> tuple[pl.DataFrame, ForecastInputs]:
    events = (read_dataset(root, "news_earnings_hist").filter(pl.col("symbol").is_in(names))
              .rename({"acceptance_et": "release_ts"}).sort("release_ts"))
    texts = read_dataset(root, "edgar_8k").select("accession", "text")
    releases = (events.rename({"release_ts": "acceptance_et"})
                .join(texts, on="accession", how="left")
                .select("symbol", "accession", "acceptance_et", "text"))
    stories = (pl.read_parquet(root / "parquet" / "news_panel" / "assigned.parquet")
               .select("symbol", "created_at_et", "updated_at_et", "headline"))
    filings = read_dataset(root, "edgar_filings").select("symbol", "form", "acceptance_et",
                                                         "items")
    facts = pl.concat([read_dataset(root, "xbrl_facts"), read_dataset(root, "screener_xbrl")],
                      how="diagonal_relaxed").filter(pl.col("symbol").is_in(names))
    bars = (read_dataset(root, "news_bars").filter(pl.col("symbol").is_in([*names, bench]))
            .select("symbol", "date", "close"))
    return events, ForecastInputs(releases, stories, filings, facts, bars)


def group(item: str) -> str:
    """prior_release_text_3 -> prior_release_text; price_context_AAPL -> price_context."""
    for prefix in ("prior_release_text", "price_context"):
        if item.startswith(prefix):
            return prefix
    return item


def md_counts(title: str, c: Counter, total: int) -> list[str]:
    out = [f"## {title}", "", "| item | events | share |", "|---|---|---|"]
    out += [f"| {k} | {v} | {v / total:.0%} |" for k, v in c.most_common()] or ["| none | 0 | |"]
    return [*out, ""]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, nargs="+", required=True)
    args = ap.parse_args()
    fc, cfg, sectors = load_forecast_config(CONFIG)
    root, bench = cfg.paths.data_dir, fc.price_context.benchmark
    names = [s for s in cfg.universe.symbols if s != bench]
    events, inp = load_inputs(root, names, bench)
    events = events.filter(pl.col("release_ts").dt.year().is_in(args.years))
    sessions = sorted(inp.bars.filter(pl.col("symbol") == bench)["date"].to_list())

    skips, missing, rows = Counter(), Counter(), []
    for ev in events.iter_rows(named=True):
        c = forecast_cutoff(ev["release_ts"], sessions, fc.cutoff, cfg.holdout_year,
                            unseal_holdout=False)
        if c.ts is None:
            skips[c.skip] += 1
            continue
        b = build_forecast_payload(ev, sectors.get(ev["symbol"]), c.ts, inp, fc,
                                   cfg.financials, cfg.holdout_year)
        missing.update({group(m) for m in b.missing})
        rows.append({"symbol": ev["symbol"], "accession": ev["accession"],
                     "release_ts": ev["release_ts"], "cutoff_ts": c.ts,
                     "n_sources": len(b.sources), "missing": ",".join(b.missing),
                     "payload_json": json.dumps(b.payload, default=str)})

    out = pl.DataFrame(rows)
    write_parquet(out, root / "parquet" / "forecast_payloads" / "payloads.parquet")
    n = events.height
    chars = out["payload_json"].str.len_chars() if out.height else pl.Series([0])
    lines = [
        "# 8-K forecast payload checks", "",
        f"Years {args.years}; lead {fc.cutoff.lead_sessions} sessions "
        f"(placeholder, not confirmed); cutoff at {fc.cutoff.time_et} ET. No returns, no LLM.", "",
        f"- Item 2.02 events: {n}, names: {events['symbol'].n_unique()}",
        f"- Payloads built: {out.height}; skipped: {sum(skips.values())}",
        f"- Payload size (chars): median {int(chars.median())}, max {int(chars.max())}",
        "- Point-in-time guard passed on every built payload (it raises otherwise).", "",
        *md_counts("Skipped events", skips, max(n, 1)),
        *md_counts("Missing components (events with at least one)", missing, max(out.height, 1)),
    ]
    rp = Path("reports/forecast_8k/payload_checks.md")
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
