"""Why evidence quotes of a v2 run were rejected (diagnostic only; changes nothing).

    uv run python scripts/quote_diagnostic.py reports/v2_nodes/runs/<job>_<id> [...]

Re-renders the prompts of the run's events with the same code, checks that each prompt hash
equals the run's (same input), and sorts every quote that fails the word-for-word check
(tc.agents.llm_nodes.missing_quotes) into:
- formatting only: the same letters and digits in the same order (other hyphen or space
  characters, curly quotes, bullets, spacing);
- verbatim pieces joined with "...": each piece passes the letters-and-digits test;
- wording differs: anything else (changed, added or invented words).
Per answer: valid as is / rejected for formatting or "..." only / has a changed-wording quote.
Writes <run>/quote_diagnostic.json.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def letters_digits(s: str) -> str:
    return re.sub(r"[^0-9a-z]", "", unicodedata.normalize("NFKC", s).lower())


def evidence(raw: str) -> list[str] | None:
    try:
        obj = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip())
    except (json.JSONDecodeError, AttributeError):
        return None
    ev = obj.get("evidence") if isinstance(obj, dict) else None
    return ev if isinstance(ev, list) else None


def classify(q: str, src: str, src_ld: str) -> str | None:
    """None: passes the word-for-word check."""
    if q.strip() and q in src:
        return None
    if letters_digits(q) and letters_digits(q) in src_ld:
        return "formatting_only"
    parts = [x for x in re.split(r"\.\.\.|…", q) if letters_digits(x)]
    if len(parts) > 1 and all(letters_digits(x) in src_ld for x in parts):
        return "pieces_joined_with_ellipsis"
    return "wording_differs"


def run(run_dir: Path) -> dict:
    spec = importlib.util.spec_from_file_location("run_v2_nodes",
                                                  ROOT / "scripts" / "run_v2_nodes.py")
    rv = importlib.util.module_from_spec(spec)
    sys.modules["run_v2_nodes"] = rv
    spec.loader.exec_module(rv)
    recs = [json.loads(x) for x in (run_dir / "node_records.jsonl").open(encoding="utf-8")
            if x.strip()]
    ran = [r for r in recs if r.get("ran")]
    ids = {r["event_id"] for r in ran}
    nodes = sorted({r["node"] for r in ran})
    with tempfile.TemporaryDirectory() as tmp:
        rv.render_prompts(nodes, Path(tmp), [e for e in rv.events_for(nodes)
                                             if e["event_id"] in ids])
        prompts = {(p["node"], p["event_id"]): p for p in
                   map(json.loads, (Path(tmp) / "prompts.jsonl").open(encoding="utf-8"))}
    from tc.agents import llm_nodes as ln
    schemas = {"text_features": ln.text_features_spec("decision_ts").schema,
               "event_classifier": ln.event_classifier_spec("decision_ts").schema}
    quotes, answers, hashes, examples = Counter(), Counter(), Counter(), []
    rules = Counter()
    for r in ran:
        p = prompts.get((r["node"], r["event_id"]))
        if p is None:
            hashes["no_prompt"] += 1
            continue
        hashes["same" if p["prompt_hash"] == r.get("prompt_hash") else "different"] += 1
        src = "\n".join(m["content"] for m in p["messages"] if m["role"] == "user")
        # validity under the register's rules and under evaluation.strict_validity_report;
        # quotes are checked against the whole user message (the node uses the documents in it)
        raw = r.get("raw") or ""
        ans, why = ln.parse_answer(raw, schemas[r["node"]], src)
        rules[f"{r['node']}: rules {'valid' if ans else str(why).split(':')[0]}"] += 1
        rules[f"{r['node']}: strict {'valid' if ln.strict_valid(raw, schemas[r['node']], src) else 'invalid'}"] += 1
        if ans is not None:  # pre-existing: an enum field also takes true/false or 0.0
            objs = ln._json_objects(raw)[0]
            o = objs[0] if objs else {}
            if any(type(getattr(ans, k, None)) is int and isinstance(v, (bool, float))
                   for k, v in o.items()):
                rules[f"{r['node']}: valid, an enum field written as true/false or a decimal"] += 1
        ev = evidence(r.get("raw") or "")
        if ev is None:
            answers[f"{r['node']}: not parsed"] += 1
            continue
        cls = [c for q in ev if (c := classify(q, src, letters_digits(src)))]
        for q in ev:
            c = classify(q, src, letters_digits(src))
            if c:
                quotes[c] += 1
                if c == "wording_differs" and len(examples) < 50:
                    examples.append({"node": r["node"], "event_id": r["event_id"],
                                     "quote": q[:300]})
        key = ("valid_as_is" if not cls else "has_wording_differs"
               if "wording_differs" in cls else "formatting_or_ellipsis_only")
        answers[f"{r['node']}: {key}"] += 1
    out = {"run": str(run_dir), "prompt_hash": dict(hashes), "quotes": dict(quotes),
           "answers": dict(sorted(answers.items())), "rules": dict(sorted(rules.items())),
           "wording_differs_examples": examples}
    (run_dir / "quote_diagnostic.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def main() -> None:
    for d in sys.argv[1:]:
        o = run(Path(d))
        print(Path(d).name, "| prompt hash:", o["prompt_hash"], "| quotes:", o["quotes"])
        for k, v in {**o["answers"], **o["rules"]}.items():
            print(f"   {v:4d}  {k}")


if __name__ == "__main__":
    main()
