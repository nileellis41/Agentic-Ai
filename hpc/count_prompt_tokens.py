"""Count every rendered prompt with every served model's own tokenizer and chat template.

Standalone (standard library + transformers): on Torch it runs inside the vLLM container, so the
tokenizer and chat template are the ones vLLM serves with.

    apptainer exec --bind $SCRATCH $SCRATCH/containers/vllm.sif python3 \
        hpc/count_prompt_tokens.py <dir with prompts.jsonl and models.json> --hf-home $HF_HOME

prompts.jsonl (scripts/run_v2_nodes.py --render-prompts): one rendered prompt per line
(node, event_id, prompt_hash, messages). models.json: served model -> {hf_id,
chat_template_kwargs}. The whole prompt is counted: system and user message with the chat
template and the generation prompt (as vLLM /tokenize with add_generation_prompt).

Speed-up (Nile 2026-12-08): models are grouped by the SHA-256 of their tokenizer.json, and each
distinct tokenizer encodes the message texts once (Llama 3.1 8B, 3.1 70B and 3.3 70B share
one). Each model's chat-template overhead is measured once: the tokens of the full rendered
prompt minus the tokens of its message texts. A model's count is then message tokens +
overhead. The overhead is checked against the full render on --verify prompts per model (and on
every prompt whose message text has leading or trailing whitespace, which a template may trim);
any difference stops the count, or with --full the model is counted by full render. Each
model's weights folder is the single snapshot of its hf_id under <hf-home>/hub, or --snapshot
name=<folder>. Writes <dir>/prompt_tokens.csv: node, event_id, prompt_hash, model, tokens,
tokenizer (the snapshot folder name), and <dir>/count_meta.json (groups, overheads, checks,
timings).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import time
from pathlib import Path


def snapshot(hf_home: Path, hf_id: str) -> Path:
    snaps = sorted((hf_home / "hub" / f"models--{hf_id.replace('/', '--')}" / "snapshots")
                   .glob("*"))
    if len(snaps) != 1:
        raise SystemExit(f"{hf_id}: expected one snapshot under {hf_home}/hub, found "
                         f"{[s.name for s in snaps]}; pass --snapshot")
    return snaps[0]


def tokenizer_hash(folder: Path) -> str:
    f = folder / "tokenizer.json"
    if not f.is_file():  # no fast tokenizer file: every tokenizer file together
        h = hashlib.sha256()
        for p in sorted(folder.glob("tokenizer*")) + sorted(folder.glob("*.model")):
            h.update(p.read_bytes())
        return h.hexdigest()
    return hashlib.sha256(f.read_bytes()).hexdigest()


def full_count(tok, messages: list[dict], kw: dict) -> int:  # noqa: ANN001
    text = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, **kw)
    return len(tok(text, add_special_tokens=False)["input_ids"])


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--hf-home", type=Path)
    p.add_argument("--snapshot", action="append", default=[], help="model=folder")
    p.add_argument("--only", nargs="*", help="count only these models")
    p.add_argument("--verify", type=int, default=50,
                   help="prompts per model checked against the full render")
    p.add_argument("--full", action="store_true",
                   help="count a model by full render when its overhead check fails")
    p.add_argument("--out", type=Path, help="default <folder>/prompt_tokens.csv")
    a = p.parse_args()
    from transformers import AutoTokenizer

    models = json.loads((a.folder / "models.json").read_text(encoding="utf-8"))["models"]
    if a.only:
        models = {k: v for k, v in models.items() if k in a.only}
    given = dict(s.split("=", 1) for s in a.snapshot)
    rows = [json.loads(line) for line in
            (a.folder / "prompts.jsonl").open(encoding="utf-8") if line.strip()]
    folders = {m: Path(given[m]) if m in given else snapshot(a.hf_home, s["hf_id"])
               for m, s in models.items()}
    groups: dict[str, list[str]] = {}
    for m in sorted(models):
        groups.setdefault(tokenizer_hash(folders[m]), []).append(m)
    rng = random.Random(20261208)
    meta: dict = {"prompts": len(rows), "groups": [], "models": {}}
    out = a.out or a.folder / "prompt_tokens.csv"
    tmp = out.with_suffix(".csv.part")
    t_all = time.perf_counter()
    with tmp.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["node", "event_id", "prompt_hash", "model", "tokens", "tokenizer"])
        for h, names in groups.items():
            t0 = time.perf_counter()
            base = AutoTokenizer.from_pretrained(str(folders[names[0]]))
            cache: dict[str, int] = {}  # message text -> tokens (system prompts repeat)

            def n_text(s: str, base=base, cache=cache) -> int:  # noqa: ANN001
                if s not in cache:
                    cache[s] = len(base(s, add_special_tokens=False)["input_ids"])
                return cache[s]
            body = [sum(n_text(msg["content"]) for msg in r["messages"]) for r in rows]
            t_enc = time.perf_counter() - t0
            meta["groups"].append({"tokenizer_sha256": h, "models": names,
                                   "encode_seconds": round(t_enc, 1)})
            for m in names:
                t1 = time.perf_counter()
                tok = AutoTokenizer.from_pretrained(str(folders[m]))
                kw = models[m].get("chat_template_kwargs") or {}
                trimmed = [i for i, r in enumerate(rows)
                           if any(x["content"] != x["content"].strip() for x in r["messages"])]
                plain = [i for i in range(len(rows)) if i not in set(trimmed)]
                probe = sorted(rng.sample(plain, min(a.verify, len(plain))))
                diffs = {i: full_count(tok, rows[i]["messages"], kw) - body[i]
                         for i in probe + trimmed}
                overheads = sorted(set(diffs.values()))
                exact = len(overheads) == 1
                if not exact and not a.full:
                    raise SystemExit(f"{m}: template overhead not constant {overheads[:5]} on "
                                     f"{len(diffs)} checked prompts; rerun with --full")
                for i, r in enumerate(rows):
                    n = (body[i] + overheads[0] if exact
                         else full_count(tok, r["messages"], kw))
                    w.writerow([r["node"], r["event_id"], r["prompt_hash"], m, n,
                                folders[m].name])
                meta["models"][m] = {
                    "tokenizer_sha256": h, "overhead": overheads[0] if exact else None,
                    "checked_prompts": len(diffs), "whitespace_prompts_checked": len(trimmed),
                    "method": "message tokens + overhead" if exact else "full render",
                    "seconds": round(time.perf_counter() - t1, 1)}
                print(f"{m}: overhead {meta['models'][m]['overhead']}, "
                      f"{meta['models'][m]['method']}, checked on {len(diffs)} prompts",
                      flush=True)
    tmp.replace(out)
    meta["total_seconds"] = round(time.perf_counter() - t_all, 1)
    (out.parent / "count_meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"-> {out} ({meta['total_seconds']} s)")


if __name__ == "__main__":
    main()
