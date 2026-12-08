"""Coverage of the token limit (step 4, Nile 2026-12-08): events that run vs skip over the limit,
for text_features and event_classifier, by year and form, at the approved limit
(llm_roles.<node>.max_input_tokens) and, for reference only, at other limits (--reference;
Nile asked for 24,000 and 48,000). Run or skip uses the highest count over every served model.
Also the token percentiles (50/75/90/95/99) of that highest count after the cleanup, per node
and per model, and which model sets the highest count most often.

    uv run python scripts/token_coverage.py <prompts folder> [--reference 24000 48000]

The folder holds prompt_tokens.csv, prompts_index.csv and render_skips.jsonl
(scripts/run_v2_nodes.py --render-prompts + hpc/count_prompt_tokens.py). Writes
reports/coverage/: coverage.md, coverage_by_year_form.csv, token_percentiles.csv.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import polars as pl

import decisions
from tc.agents.token_counts import per_event, read_counts

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "coverage"
PCTS = (50, 75, 90, 95, 99)
NODES = ("text_features", "event_classifier")


def pct(values: list[int]) -> dict[str, int]:
    v = sorted(values)
    return {f"p{p}": v[min(len(v) - 1, round(p / 100 * (len(v) - 1)))] for p in PCTS}


def coverage(ev: pl.DataFrame, limits: dict[str, int]) -> pl.DataFrame:
    """node, limit, limit_kind, year, form, run, skipped_over_limit."""
    out = []
    for kind, lim in limits.items():
        out.append(ev.group_by("node", "year", "form").agg(
            (pl.col("max_tokens") <= lim).sum().alias("run"),
            (pl.col("max_tokens") > lim).sum().alias("skipped_over_limit"))
            .with_columns(pl.lit(lim).alias("limit"), pl.lit(kind).alias("limit_kind")))
    return (pl.concat(out).select("node", "limit", "limit_kind", "year", "form", "run",
                                  "skipped_over_limit")
            .sort("node", "limit", "year", "form"))


def md_table(df: pl.DataFrame) -> list[str]:
    cols = df.columns
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(f"{v:,}" if isinstance(v, int) and not isinstance(v, bool)
                                and c not in ("year",) else str(v)
                                for c, v in zip(cols, r, strict=True)) + " |"
              for r in df.iter_rows()]
    return lines


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--reference", type=int, nargs="*", default=[24000, 48000])
    a = p.parse_args()
    counts = read_counts(a.folder / "prompt_tokens.csv")
    idx = pl.read_csv(a.folder / "prompts_index.csv", schema_overrides={"event_id": pl.Utf8})
    ev = per_event(counts).join(idx, on=["node", "event_id"], how="left")
    if ev["year"].null_count():
        raise SystemExit("events without an index row: render again")
    approved = {n: int(decisions.get(f"llm_roles.{n}.max_input_tokens")) for n in NODES}
    if len(set(approved.values())) != 1:
        raise SystemExit(f"the two nodes have different limits {approved}: report per node")
    lim = next(iter(approved.values()))
    limits = {"approved": lim, **{f"reference {r:,}": r for r in a.reference}}
    cov = coverage(ev, limits)
    skips = [json.loads(x) for x in (a.folder / "render_skips.jsonl").read_text(
        encoding="utf-8").splitlines() if x.strip()]

    pr = []
    for node in NODES:
        sub = ev.filter(pl.col("node") == node)
        pr.append({"node": node, "model": "highest over models", "events": sub.height,
                   **pct(sub["max_tokens"].to_list())})
        for m in sorted(counts["model"].unique()):
            c = counts.filter((pl.col("node") == node) & (pl.col("model") == m))
            pr.append({"node": node, "model": m, "events": c.height, **pct(c["tokens"].to_list())})
    pcts = pl.DataFrame(pr)
    top = ev.group_by("node", "max_model").len().sort("node", "len", descending=[False, True])
    tok = sorted(set(counts["tokenizer"]))

    OUT.mkdir(parents=True, exist_ok=True)
    cov.write_csv(OUT / "coverage_by_year_form.csv")
    pcts.write_csv(OUT / "token_percentiles.csv")
    L = ["# Token-limit coverage", "",
         f"Prompts: `{a.folder}`. Every prompt is the whole rendered prompt (system message, "
         "user message, chat template, generation prompt), text_features after the cleaned "
         "diff (llm_roles.text_features.change_method = cleaned_sentence_diff). An event runs on "
         "every model when its highest count over the six served models is within the limit; "
         "otherwise it is skipped as over_limit on every model.", "",
         f"Approved limit: llm_roles.text_features.max_input_tokens = "
         f"llm_roles.event_classifier.max_input_tokens = {lim:,} (Qwen2.5-72B native 32,768 - "
         f"1,024 output - 256 margin). Reference limits (not approved, for comparison only): "
         f"{', '.join(f'{r:,}' for r in a.reference)}. Qwen2.5-72B's native context is 32,768; "
         "a limit above about 31,700 would need YaRN, which is not used.", "",
         f"Tokenizers counted: {', '.join(tok)}.", ""]
    L += ["## Totals", ""]
    tot = cov.group_by("node", "limit_kind", "limit").agg(pl.col("run").sum(),
                                                          pl.col("skipped_over_limit").sum()
                                                          ).sort("node", "limit")
    tot = tot.with_columns((pl.col("run") / (pl.col("run") + pl.col("skipped_over_limit")))
                           .round(3).alias("share_run"))
    L += md_table(tot) + [""]
    nskip = {}
    for s in skips:
        nskip[(s["node"], s["skip_reason"])] = nskip.get((s["node"], s["skip_reason"]), 0) + 1
    L += ["Events with no input at all (not counted above): " + ", ".join(
        f"{n} {r} {c}" for (n, r), c in sorted(nskip.items())) + ".", ""]
    for node in NODES:
        L += [f"## {node}: run / skipped by year and form", ""]
        sub = cov.filter(pl.col("node") == node)
        wide = None
        for kind in limits:
            k = sub.filter(pl.col("limit_kind") == kind).select(
                "year", "form", pl.format("{} / {}", "run", "skipped_over_limit").alias(kind))
            wide = k if wide is None else wide.join(k, on=["year", "form"], how="full",
                                                    coalesce=True)
        L += md_table(wide.sort("year", "form")) + [""]
    L += ["## Token percentiles (after the cleanup)", "",
          "Highest count over the models per event, then each model's own count.", ""]
    L += md_table(pcts) + [""]
    L += ["## Model with the highest count", ""] + md_table(top) + [""]
    (OUT / "coverage.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
