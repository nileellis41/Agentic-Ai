"""Prompt token counts of the LLM role v2 nodes and the run set they decide (Nile 2026-12-08).

The prompts are rendered once (scripts/run_v2_nodes.py --render-prompts -> prompts.jsonl) and
counted with every served model's own tokenizer and chat template
(hpc/count_prompt_tokens.py -> prompt_tokens.csv: node, event_id, prompt_hash, model, tokens,
tokenizer). An event runs on every model when its highest count over the served models is
within llm_roles.<node>.max_input_tokens; otherwise it is skipped as over_limit on every
model, so every model runs exactly the same event set. Each model's vLLM --max-model-len is the
largest node limit plus its output limit (tc.llm.vllm.output_limit; Nile 2026-12-09).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import polars as pl

import decisions
from tc.agents.llm_nodes import TokenTable, served_models
from tc.llm.served import SERVED

COLUMNS = ("node", "event_id", "prompt_hash", "model", "tokens", "tokenizer")


def read_counts(path: Path) -> pl.DataFrame:
    df = pl.read_csv(path, schema_overrides={"event_id": pl.Utf8, "tokens": pl.Int64})
    missing = set(COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"{path}: missing columns {sorted(missing)}")
    served = set(served_models())
    have = set(df["model"].unique())
    if have != served:
        raise ValueError(f"{path}: counts for {sorted(have)}, the served models are "
                         f"{sorted(served)}")
    per = df.group_by("node", "event_id", "prompt_hash").agg(pl.col("model").n_unique())
    short = per.filter(pl.col("model") < len(served))
    if short.height:
        raise ValueError(f"{path}: {short.height} prompts are not counted for every model")
    return df


def token_table(counts: pl.DataFrame) -> TokenTable:
    table: dict[str, dict[str, int]] = {}
    for r in counts.iter_rows(named=True):
        table.setdefault(r["prompt_hash"], {})[r["model"]] = int(r["tokens"])
    return TokenTable(table=table, models=tuple(sorted(counts["model"].unique())))


def per_event(counts: pl.DataFrame) -> pl.DataFrame:
    """node, event_id, prompt_hash, max_tokens, max_model (ties: first model name)."""
    top = (counts.sort(["node", "event_id", "tokens", "model"], descending=[False, False, True,
                                                                            False])
           .group_by("node", "event_id", maintain_order=True).first())
    return top.select("node", "event_id", "prompt_hash", pl.col("tokens").alias("max_tokens"),
                      pl.col("model").alias("max_model"))


def limit(node: str) -> int:
    return int(decisions.get(f"llm_roles.{node}.max_input_tokens"))


def with_run_flag(counts: pl.DataFrame) -> pl.DataFrame:
    """per_event plus `runs` (max_tokens within the node's approved limit)."""
    ev = per_event(counts)
    limits = {n: limit(n) for n in ev["node"].unique()}
    return ev.with_columns(pl.struct("node", "max_tokens").map_elements(
        lambda r: r["max_tokens"] <= limits[r["node"]], return_dtype=pl.Boolean).alias("runs"))


def max_model_len(nodes: list[str], model: str, output: int) -> int:
    """Nile 2026-12-09 (final touches 3): the largest llm_roles.<node>.max_input_tokens over
    `nodes` plus `model`'s output limit, the same rule for every job whatever the run set holds.
    Raises when that is over the model's native context (tc.llm.served)."""
    if not nodes:
        raise ValueError("no token-limited node: nothing to serve")
    n = max(limit(node) for node in nodes) + int(output)
    native = SERVED[model].native_context if model in SERVED else None
    if native is not None and n > native:
        raise ValueError(f"{model}: max_model_len {n} (max_input_tokens + output limit {output}) "
                         f"is over its native context {native}")
    return n


def event_set_hash(events: list[dict]) -> str:
    """SHA-256 of the sorted (node, event_id) pairs a job runs."""
    keys = sorted(("event_classifier" if "filing" in e else "text_features", str(e["event_id"]))
                  for e in events)
    return hashlib.sha256("\n".join(f"{n}\t{i}" for n, i in keys).encode()).hexdigest()
