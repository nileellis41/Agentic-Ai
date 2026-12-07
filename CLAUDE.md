# Rules for Claude Code: Agentic AI project

Project root: C:\dev\NYU\VIP\Agentic Ai. Ignore the OneDrive copy.

## Who decides

- Nile owns every design choice: universe, signals, thresholds, sizes, cut fractions,
  triggers, prompt inputs, models, windows, costs, pass criteria, where freed weight goes.
- Claude implements. Claude never fills a missing choice with a default, a "reasonable"
  value, a placeholder, or its own reinterpretation of Nile's wording.

## The decision register

- Every tunable value lives in `config/decisions.yaml`. Code reads values only through
  `decisions.get("key.path")`. No literals for anything listed there.
- Each entry has `status: approved | pending | confirm`. Only `approved` can be used.
  `decisions.get` raises `DecisionPending` on anything else. Do not catch it.
- When a task needs a value that is not approved:
  1. Add or update the entry with `status: pending` and at most 3 `options`, one line each.
  2. Append the question to `docs/open_questions.md` with the date.
  3. Stop and tell Nile. Do not write code that depends on the answer.
- Never change an `approved` value. Never set `status: approved`. Only Nile does.
- If Nile's instruction is ambiguous, ask. Do not pick the closest reading.

## Before writing code

- Restate the task in one paragraph and list every register key it touches with its status.
  If any key is not approved, stop.
- One task per session. No refactors, renames or extras outside the task.

## Architecture (fixed by Nile)

- Every LLM call runs as a node inside the LangGraph agent graph. No standalone LLM scripts.
- The LLM answers one fixed question per call and returns a fixed schema (enum or numeric
  fields). It never sets size, weight, timing or direction. An action table in the register
  maps its answer to what the book does.
- Single-name prompts are text only: no prices, returns, volatility or VIX unless the
  register says otherwise.
- Every LLM answer must quote its evidence from the input.

## Data integrity

- 2025 is sealed. Never read, print or score any 2025 price, filing or news.
- Point-in-time: a decision sees only data released before it.
- Pre-register and freeze (hash design, config, code, data) before the first scored result.
- LLM results count only for years after the model's training cutoff.

## Reporting

- Reports show results and the register keys used with their values.
- No "recommended" choices in reports. Options go in `docs/open_questions.md`.
- Say what was tested in plain words. If a design choice was not Nile's, say so.

## Git

- Commit at the end of every task. The message lists the register keys added or changed.
