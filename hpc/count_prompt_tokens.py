"""Count every rendered prompt with every served model's own tokenizer and chat template.

Standalone (standard library + transformers): on Torch it runs inside the vLLM container, so the
tokenizer and chat template are the ones vLLM serves with.

    apptainer exec --bind $SCRATCH $SCRATCH/containers/vllm.sif python3 \
        hpc/count_prompt_tokens.py <dir with prompts.jsonl and models.json> --hf-home $HF_HOME

prompts.jsonl (scripts/run_v2_nodes.py --render-prompts): one rendered prompt per line
(node, event_id, prompt_hash, messages). models.json: served model -> {hf_id,
chat_template_kwargs}. The whole prompt is counted: system and user message with the chat
template and the generation prompt (as vLLM /tokenize with add_generation_prompt). Each model's
weights folder is the single snapshot of its hf_id under <hf-home>/hub, or --snapshot
name=<folder>. Writes <dir>/prompt_tokens.csv: node, event_id, prompt_hash, model, tokens,
tokenizer (the snapshot folder name).
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def snapshot(hf_home: Path, hf_id: str) -> Path:
    snaps = sorted((hf_home / "hub" / f"models--{hf_id.replace('/', '--')}" / "snapshots")
                   .glob("*"))
    if len(snaps) != 1:
        raise SystemExit(f"{hf_id}: expected one snapshot under {hf_home}/hub, found "
                         f"{[s.name for s in snaps]}; pass --snapshot")
    return snaps[0]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--hf-home", type=Path)
    p.add_argument("--snapshot", action="append", default=[], help="model=folder")
    a = p.parse_args()
    from transformers import AutoTokenizer

    models = json.loads((a.folder / "models.json").read_text(encoding="utf-8"))["models"]
    given = dict(s.split("=", 1) for s in a.snapshot)
    rows = [json.loads(line) for line in
            (a.folder / "prompts.jsonl").open(encoding="utf-8") if line.strip()]
    out = a.folder / "prompt_tokens.csv"
    tmp = out.with_suffix(".csv.part")
    with tmp.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["node", "event_id", "prompt_hash", "model", "tokens", "tokenizer"])
        for name, spec in sorted(models.items()):
            folder = Path(given[name]) if name in given else snapshot(a.hf_home, spec["hf_id"])
            tok = AutoTokenizer.from_pretrained(str(folder))
            kw = spec.get("chat_template_kwargs") or {}
            texts = [tok.apply_chat_template(r["messages"], tokenize=False,
                                             add_generation_prompt=True, **kw) for r in rows]
            ids = tok(texts, add_special_tokens=False)["input_ids"]
            for r, i in zip(rows, ids, strict=True):
                w.writerow([r["node"], r["event_id"], r["prompt_hash"], name, len(i),
                            folder.name])
            print(f"{name}: {len(rows)} prompts counted ({folder.name})", flush=True)
    tmp.replace(out)
    print(f"-> {out}")


if __name__ == "__main__":
    main()
