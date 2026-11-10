# Handoff: Agentic AI contamination deliverables (draft, 2026-11-04)

Drafts built from existing logs only. No API calls were made, no existing script or result
was edited, and no 2025 (holdout) return was read.

## Files produced

| File | What it is |
|---|---|
| `Agentic_AI_Contamination_Report.docx` | Report, 13 pages, sections 0 to 11 plus glossary. Built on the APM validation doc's styles |
| `Agentic_AI_Presentation.pptx` | 10-slide deck built from `docs/reference/Nile_VIP_Midterm_Presentation.pptx` (slides duplicated and edited). Author: Nile Ellis. Speaker notes on every slide |
| `script.md` | 1,079-word talk (about 8 minutes); same text as the speaker notes |
| `compute_metrics.py` | Reads logs and the event table, writes `outputs/*.csv`. Run with `uv run python reports/agentic/compute_metrics.py` |
| `figures_data.py` | Formats every number once from the CSVs; report, deck and script all use it |
| `make_figures.py` | Original diagrams in `outputs/figures/` (architecture, timeline, four card drawings) |
| `build_report.py`, `build_deck.py` | Build the docx, and the pptx plus `script.md`. `build_deck.py` needs `PPTX_SKILL` set to the pptx skill directory (it uses that skill's `add_slide.py` and `clean.py`) |
| `check_numbers.py` | Audits every number in the deck, notes, script and report; writes `outputs/number_check.csv` |

Rebuild order: `compute_metrics.py`, `make_figures.py`, `build_report.py`, `build_deck.py`, `check_numbers.py`.

## Final sanity check

| Check | Result |
|---|---|
| Every number traces to `outputs/*.csv` | Pass: 437 numbers from CSVs, 92 dates, 43 design constants (each with its source in `check_numbers.py`), 7 section numbers or counts, 0 unexplained. Limit: a number counts as traced if it equals any CSV-derived value, so it shows provenance, not that each number sits in the right sentence |
| No placeholders, template leftovers or old notes | Pass: no WTI, wheat, model names from the APM deck, or placeholder text. All 10 slides carry new notes |
| pptx skill validator | Pass (`validate.py --original` the template) |
| Render, no overflow | Pass: every slide and page rendered through PowerPoint and Word and inspected. Slides 2, 6, 8 and 9 were fixed after the first render |
| docx validator | Pass against the reference doc as baseline. Without a baseline it reports 2 schema errors in `styles.xml` that the reference document already contains |
| Em dashes | None in the deck, script or report |

## Decisions used (user, 2026-11-04)

- Direction = sign(score); P(up) = (score + 1) / 2 for AUC and Brier.
- Cutoff: Anthropic's published values for Claude Sonnet 4.6 (reliable Aug 2025, training data
  Jan 2026, read from https://platform.claude.com/docs/en/models/sonnet-4-6/overview). Recall ladder later.
- Write now, mark missing numbers pending. No API spend.
- JEV, the CNN side arm, cross-temperature stability and M&A are dropped from these drafts. JEV and
  the CNN go into the next full rerun.

## Numbers marked pending

From `outputs/pending.csv`:

| Item | Blocked by |
|---|---|
| Contamination gap, pre minus post, with bootstrap CI | No settled post-cutoff events; live window settles from the Nov 5 close |
| Recall probes | Not run; API credit |
| Planted leak | Not run; API credit |
| Shuffled labels | Not run; needs more than 9 scored events to mean anything |
| Look-ahead trap | Not run; API credit |
| Remaining 38 events of 2024 | API credit; user approval |
| Backtest KPIs (P/L, Sharpe with CI, max drawdown), pre and post | No `event_flags` dataset or `config/cutoffs.yaml`; all positions are zero |
| Benchmarks: always-majority, random, buy-and-hold | Backtest not run |
| Live forward scoring returns (5 events) | First decision open is Nov 5, 2026; settle afterwards |
| LLM latency per call | Not logged; only tool latency is |
| JEV block rate | JEV not integrated |
| Cross-temperature stability | Dropped: temperature fixed at 0 |
| Measured effective cutoff | Deferred to full rerun |

## Open items

1. **Inconsistency in an existing result.** `reports/agentic_arm_2024.md` says "Events with both
   scores: 8" but computes IC and hit rate on each variant's own 9 events (0.770 vs 0.695). On the
   8 paired events IC is 0.810 vs 0.707. The new report states both and uses the paired figures for
   the masking ablation. The original file was not edited.
2. **Live scoring needs API credit.** 55 more events are queued on the Nov 5 to 10 calendars. A
   missed live window cannot be rerun.
3. **All 5 live press releases were cut at 12,000 characters**, and all 4 live tool calls returned
   `not_found` (no ingested history for live names). Both are in the report's limitations.
4. **Live set was hand-picked.** A seeded selection rule should replace it before more scoring.
5. **CNN side arm needs a design** (inputs, target, framework). The framework is a new dependency
   and needs approval under CLAUDE.md rule 10.
6. **JEV needs early-access approval** before the full rerun.
7. After the live events settle, rerun the build chain to replace "pending" with real values. The
   report and deck text around those numbers will then need a manual reread.
