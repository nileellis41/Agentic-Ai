"""Version C, LLM risk overlay on V1 (docs/overlay_prereg.md).

    uv run python scripts/run_overlay.py inputs --periods dev y2024 y2026
    uv run --env-file=../.env --env-file=.env python scripts/run_overlay.py call \
        --model llama --period dev --limit 40              # format pilot (2023, never scored)
    uv run python scripts/run_overlay.py freeze
    uv run --env-file=../.env --env-file=.env python scripts/run_overlay.py call \
        --model llama --period y2024                       # OpenRouter, the primary result
    uv run python scripts/run_overlay.py score --model llama --period y2024
    # HPC (vLLM serving the same model id):
    python scripts/run_overlay.py call --model llama --period y2024 --tag hpc \
        --base-url http://localhost:8000/v1 --revision <hf-commit> --no-route
    uv run python scripts/run_overlay.py agree --model llama --period y2024 --tags openrouter hpc

`call` on a scored period requires the freeze; `dev` never computes a return.

LEGACY (2026-12-07, LLM role v2): this script is overlay v1, kept only so v1 can be reproduced.
The weekly whole-book call and the pre- and post-earnings triggers are off: `inputs` and `call`
drop those decisions unless `--legacy-v1` is given. The filing trigger is unchanged. New LLM work
runs as nodes inside the agents v2 graph (tc.agents.llm_nodes). src/tc/portfolio/legacy/overlay.py and
its prompts are frozen in reports/portfolio/frozen_C.json and are not edited.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path, PurePath, PureWindowsPath
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tc.data.cache import DiskCache  # noqa: E402
from tc.llm.backend import CachedBackend, OpenAICompatBackend  # noqa: E402
from tc.portfolio.legacy import enhanced as en  # noqa: E402
from tc.portfolio.legacy import overlay as ov  # noqa: E402

# Overlay v1 triggers switched off by LLM role v2; run only with --legacy-v1 (v1 reproduction).
LEGACY_V1_KINDS = ("weekly", "pre_earnings", "post_earnings")


def drop_legacy(rows: list[dict], legacy_v1: bool) -> list[dict]:
    return rows if legacy_v1 else [r for r in rows if r["kind"] not in LEGACY_V1_KINDS]


def base_setup(ctx: ov.Ctx):  # noqa: ANN201
    bctx = ctx.base()
    data = en.load_data(bctx)
    tg = en.make_targets(bctx, data, en.build_signals(bctx, data))
    c = bctx.cfg

    def tol(t: int, tgt) -> float:  # noqa: ANN001
        return c.tolerance_active * float(abs(tgt - tg["A2"](t)).sum() / 2)

    return data, tg, tol


def win_json(cfg: Any) -> str:  # noqa: ANN401
    """The config serialized as on Windows, where the freezes were made: Path fields with
    backslashes. On Linux (the HPC) pydantic writes forward slashes, which would change the
    frozen config hashes although nothing changed."""
    def conv(v: Any) -> Any:  # noqa: ANN401
        if isinstance(v, PurePath):
            return str(PureWindowsPath(v))
        if isinstance(v, dict):
            return {k: conv(x) for k, x in v.items()}
        return v

    upd = {k: conv(getattr(cfg, k)) for k in type(cfg).model_fields}
    return cfg.model_copy(update=upd).model_dump_json(warnings=False)


def check_frozen_portable(ctx: ov.Ctx) -> None:
    """ov.check_frozen, with the two config hashes taken in Windows form. File hashes (prereg,
    prompts, code, inputs) are byte hashes and need no change."""
    base = ctx.base()
    checks = (
        (base.out / "frozen_F2.json", en.freeze_hashes(base),
         ("config enhanced", base.cfg)),
        (ov.frozen_path(ctx), ov.freeze_hashes(ctx), ("config overlay", ctx.cfg)),
    )
    for path, now, (key, cfg) in checks:
        want = json.loads(path.read_text(encoding="utf-8"))["hashes"]
        now[key] = en._sha(win_json(cfg).encode())
        changed = sorted(k for k in want if want[k] != now.get(k))
        if changed:
            raise ov.FrozenError(f"{path.name}: frozen inputs changed: {changed}")


def cmd_inputs(ctx: ov.Ctx, a: argparse.Namespace) -> None:
    data, tg, tol = base_setup(ctx)
    for per in a.periods:
        path = ov.inputs_path(ctx, per)
        if per in ctx.cfg.scored_periods and ov.frozen_path(ctx).exists():
            raise ov.FrozenError(f"{per} inputs are frozen; they are not rebuilt")
        rows = drop_legacy(ov.build_inputs(ctx, per, data, tg, tol), a.legacy_v1)
        ov.write_jsonl(path, rows)
        kinds: dict[str, int] = {}
        for r in rows:
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        chars = sum(len(m["content"]) for r in rows for m in r["messages"])
        print(f"{per}: {len(rows)} decisions {kinds}, ~{chars / 4 / 1e6:.2f}M input tokens "
              f"-> {path.relative_to(ROOT)}")


def backend(ctx: ov.Ctx, a: argparse.Namespace) -> CachedBackend:
    m = ctx.cfg.models[a.model]
    key = os.environ[m.api_key_env] if (m.api_key_env and not a.base_url) else None
    inner = OpenAICompatBackend(
        httpx.Client(), a.base_url or m.base_url, m.model, m.timeout_s,
        a.revision or m.revision, m.seed, m.max_output_tokens, api_key=key,
        route_provider=None if a.no_route else m.route_provider,
        route_quantization=None if a.no_route else m.route_quantization,
        require_parameters=m.require_parameters,
    )
    return CachedBackend(inner, DiskCache(ROOT / "data" / "cache"), pin=inner.pin)


def cmd_call(ctx: ov.Ctx, a: argparse.Namespace) -> None:
    if a.period in ctx.cfg.scored_periods:
        check_frozen_portable(ctx)
    rows = drop_legacy(ov.read_jsonl(ov.inputs_path(ctx, a.period)), a.legacy_v1)
    if a.limit:
        step = max(1, len(rows) // a.limit)  # spread over the year and the decision kinds
        rows = rows[::step][: a.limit]
    be = backend(ctx, a)
    t0 = time.time()
    out = ov.call_all(rows, be.complete, ctx.cfg.actions.gross_levels, a.workers, be.pin or "")
    secs = time.time() - t0
    tag = a.tag + (f"_pilot{a.limit}" if a.limit else "")
    path = ov.decisions_path(ctx, a.model, a.period, tag)
    ov.write_jsonl(path, out)
    bad = sum(r["parsed"] is None for r in out)
    err = sum("error" in r for r in out)
    print(f"{len(out)} decisions in {secs:.0f}s ({be.calls} new calls, {be.cache_hits} cached); "
          f"invalid {bad - err}, transport errors {err}; tokens in {be.fresh_input_tokens:,} "
          f"out {be.fresh_output_tokens:,} -> {path.relative_to(ROOT)}")


def cmd_freeze(ctx: ov.Ctx, a: argparse.Namespace) -> None:
    print(ov.freeze(ctx))


def cmd_score(ctx: ov.Ctx, a: argparse.Namespace) -> None:
    data, tg, _ = base_setup(ctx)
    s = ov.score(ctx, a.period, a.model, a.tag, data, tg)
    print(json.dumps({k: s[k] for k in ("run", "pass", "pass_base_cost", "pass_stress",
                                        "return_given_up", "beats_c0", "sharpe_diff_p",
                                        "placebo", "decisions")}, indent=1, default=str))
    for k, v in s["series"].items():
        print(f"{k:3s} return {v['ann_return']:+.1%} sharpe {v['sharpe']:.2f} "
              f"max_dd {v['max_dd']:+.1%} gross {v['avg_gross']:.2f}")


def cmd_agree(ctx: ov.Ctx, a: argparse.Namespace) -> None:
    x, y = (ov.read_jsonl(ov.decisions_path(ctx, a.model, a.period, t)) for t in a.tags)
    py = {r["id"]: r.get("parsed") for r in y}
    same = sum(1 for r in x if r.get("parsed") == py.get(r["id"]) or (
        r.get("parsed") and py.get(r["id"]) and {k: v for k, v in r["parsed"].items()
                                                 if k in ("action", "gross", "rebalance")}
        == {k: v for k, v in py[r["id"]].items() if k in ("action", "gross", "rebalance")}))
    print(f"{a.tags[0]} vs {a.tags[1]}: same action on {same} of {len(x)} ({same / len(x):.1%})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, default=ROOT / "config" / "overlay.yaml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("inputs")
    p.add_argument("--periods", nargs="+", required=True)
    p.add_argument("--legacy-v1", action="store_true",
                   help="keep the weekly and pre/post-earnings decisions (v1 reproduction only)")
    p = sub.add_parser("call")
    p.add_argument("--legacy-v1", action="store_true",
                   help="keep the weekly and pre/post-earnings decisions (v1 reproduction only)")
    p.add_argument("--model", required=True)
    p.add_argument("--period", required=True)
    p.add_argument("--tag", default="openrouter")
    p.add_argument("--limit", type=int)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--base-url")
    p.add_argument("--revision")
    p.add_argument("--no-route", action="store_true")
    sub.add_parser("freeze")
    p = sub.add_parser("score")
    p.add_argument("--model", required=True)
    p.add_argument("--period", required=True)
    p.add_argument("--tag", default="openrouter")
    p = sub.add_parser("agree")
    p.add_argument("--model", required=True)
    p.add_argument("--period", required=True)
    p.add_argument("--tags", nargs=2, required=True)
    a = ap.parse_args()
    ctx = ov.Ctx(root=ROOT, cfg=ov.load_overlay_cfg(a.config))
    {"inputs": cmd_inputs, "call": cmd_call, "freeze": cmd_freeze, "score": cmd_score,
     "agree": cmd_agree}[a.cmd](ctx, a)


if __name__ == "__main__":
    main()
