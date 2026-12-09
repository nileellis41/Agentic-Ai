# Open questions

Questions for Nile. Each register key named here is `pending` or `confirm` in
`config/decisions.yaml`; code that needs it raises `DecisionPending` until Nile approves it.

## 2026-12-07 register migration

### Keys added as `confirm` (value in use before today, copied as is)

| Key | Value | Where it came from |
|---|---|---|
| `graph.rules.highvol_gate` | true | `tc.control.event_graph.Rules` default |
| `graph.rules.size_only_shrinks` | true | same |
| `graph.rules.pm_limits` | true | same |
| `graph.rules.playbook_no_trade` | true | same |
| `graph.rules.contam_multiplier` | true | same |
| `books.equity.bull_evidence` | react_norm +1, ret_20d_pre +1 | `tc.agents.books` E_BULL (portfolio prereg section 1) |
| `books.equity.bear_evidence` | react_norm -1, ret_20d_pre -1 | E_BEAR |
| `books.options.bull_evidence` | fcst_over_implied +1, vix_chg_5d +1, term_slope +1 | O_BULL (prereg section 2) |
| `books.options.bear_evidence` | the three negated, implied_hist_ratio +1 | O_BEAR |
| `books.hy.bull_evidence` | spread_level +1, spread_chg_4w -1, hy_trend +1, vix_chg_4w -1 | H_BULL (prereg section 3) |
| `books.hy.bear_evidence` | the four negated, vix_level +1, move_level +1 | H_BEAR |
| `pm.equity.daily_risk` | 0.005 | `tc.agents.pm.PMParams` default |
| `pm.equity.vol_col` | rv_20 | same |
| `pm.equity.name_cap` | 0.10 | same |
| `pm.options.premium_at_risk` | 0.01 | same |
| `pm.hy.max_change` | 0.5 | same |
| `pm.hy.weights` | risk_on 1.0, hold 0.5, risk_off 0.0 | literals in `tc.agents.pm._hy` |
| `cases.scaler_min_obs` | 20 | `tc.agents.cases.fit_scaler` default |
| `llm_risk.invalid_answer_keep_fraction` | 1.0 | `tc.agents.llm_risk`: invalid answer keeps the PM size |
| `llm_risk.macro_inputs.fed_doc_max_days` | 60 | `config/agentic_risk.yaml` (copied from v1 overlay) |
| `llm_risk.macro_inputs.fed_doc_chars` | 6000 | same |
| `llm_risk.macro_inputs.fed_speech_days` | 7 | same |
| `llm_risk.macro_inputs.fed_speech_chars` | 3000 | same |
| `llm_risk.macro_inputs.fed_speech_max` | 5 | same |
| `llm_risk.macro_inputs.vix_change_weeks` | 4 | `tc.agents.macro_context.vix_line` default |
| `llm_risk.seed` | 20261207 | `config/agentic_risk.yaml` models (from v1 overlay) |
| `llm_risk.max_output_tokens` | 600 | same |

Existing `confirm` key now read by code: `evaluation.sealed_year` (macro inputs, LLM nodes,
IC scorer). Until it is approved, those refuse to run.

### Keys added as `pending` (no value existed)

From the nulls of `config/agentic_risk.yaml`: `graph.gate.signal`, `graph.gate.thresholds`,
`base_book.bull_evidence`, `base_book.bear_evidence`, `base_book.pm_rule`,
`auditor.role_for_llm_cuts`, `llm_risk.keep_fractions`. (`book.name` maps to the existing
`base_book.book`; `book.freed_weight_to` to the approved `risk.freed_weight_destination`.)

Needed by the LLM role v2 nodes: `graph.llm_node_position`,
`llm_roles.text_features.change_method`, `.max_input_chars`, `.action_map`, `.ic_method`,
`.ic_grouping`; `llm_roles.alert_explainer.documents`, `.lookback_days`, `.max_input_chars`;
`llm_roles.event_classifier.answer_enum`, `.max_input_chars`.

### Questions

1. **Book builder scope.** `config/portfolio.yaml` and `tc.portfolio.engine` (costs, windows,
   gross caps, gate windows, pass tests of books E, O, H) were not moved into the register. I
   read "agent graph" as the graph nodes, not the book builder. Is the book builder in scope?
   - move every `portfolio.yaml` value into the register as `confirm`
   - leave it as a pre-registered config
   Note: `evaluation.costs_bp` (10 bp, stress 20) differs from `portfolio.yaml` (E 12/22 bp,
   H 5/20 bp).
2. **Overlay v1 values** (`config/overlay.yaml`, incl. `gross_levels`) were not moved: the file,
   `overlay.py` and the v1 prompts are hashed in `reports/portfolio/frozen_C.json`, and moving
   them would stop v1 from reproducing. Keep them out of the register?
   - keep out (v1 is legacy)
   - copy into the register as `confirm` for the record, code unchanged
3. **`llm_risk.keep_fractions` vs `risk.cut_fractions`.** The LLM Risk Manager uses shares of
   the PM size *kept*; the register has *cut* fractions. Same decision?
   - same: `risk.cut_fractions`, coSSSSde converts keep = 1 - cut
   - separate keys
4. **LLM Risk Manager node vs the approved architecture.** `tc.agents.llm_risk` lets the LLM
   pick `keep_fraction`, i.e. a size; `architecture.llm_sets_size_or_timing` is approved
   `false`. The node is not used by the v2 nodes and was not changed beyond the register.
   - retire it as legacy
   - keep it for an ablation only
5. **Gate signal.** Are `graph.gate.signal` (the graph's gate) and
   `llm_roles.alert_explainer.gate_signal` the same signal?
   - same key
   - different signals
6. **`graph.llm_node_position`** (not Nile's choice; written by Claude to wire the nodes).
   Value maps each node to `pre_cases` or `pre_risk`. Options are in the register.
7. **Format of `llm_roles.text_features.fields`** (written by Claude): field name ->
   `{type: number, min, max}` or `{type: enum, values: [...]}`, optional `description`.
   OK, or another format?
8. **`llm_roles.text_features.action_map` for numeric fields.** Enum fields map value -> entry;
   a field the map leaves out has no book action (it is still scored for IC). For a numeric
   field the code raises until a format is set.
   - numeric fields feed IC scoring only (no action)
   - map by bands: [lower, upper) -> entry
9. **`llm_roles.event_classifier.answer_enum`** did not exist; the classifier needs an answer
   set. Also, the second `filing_items` option ("add going-concern and dividend-cut text") is
   text, not 8-K item codes, and needs its own input builder; the code accepts item codes only.
10. **Prompt texts** `docs/prompts/llm_text_features.md`, `llm_alert_explainer.md`,
    `llm_event_classifier.md` are Claude's drafts.
11. **Handling written by Claude, for sign-off:**
    - text_features does not run when there is no 10-K/10-Q or no same-form filing for the same
      fiscal quarter one fiscal year earlier (a 10-K counts as fiscal quarter 4); the
      transcript is the one for the same fiscal period, shown only when there is one
    - alert_explainer does not run when its signal did not fire or no text is in the window
    - an invalid answer (not JSON, off-schema, or a quote not found) has no action and is logged
    - a quote must appear exactly, character for character, in the text shown
12. **HPC v1 job.** `hpc/overlay_vllm.sbatch` calls `run_overlay.py call` without
    `--legacy-v1`, so it now runs v1 without the weekly and earnings decisions. Add the flag to
    reproduce full v1?

## 2026-12-07 decisions (Nile) applied

Answered: questions 1 (book builder in the register; costs from evaluation.costs_bp, book O
keeps its outcome-column costs), 3 (merged into risk.cut_fractions, values are shares KEPT),
4 (old LLM Risk Manager retired to legacy), 5 (one gate: graph.gate.signal), 7 (fields set;
bool and integer-enum types added to the format), 11 (skip rule approved). Prompts (10) are
Nile's to review; not changed.

New keys: `book_builder.{E,O,H}.*` (confirm, from config/portfolio.yaml; `costs` approved),
`book_builder.vix_gate_min_days` (confirm, 250, from tc.portfolio.engine),
`evaluation.costs_bp_stress` (approved), `evaluation.text_features_pass_rule` (pending),
`llm_roles.text_features.skip_without_prior_year` (approved),
`llm_roles.event_classifier.going_concern_phrases`, `.going_concern_excerpt` (pending).
Removed: `llm_risk.keep_fractions` (merged), `llm_roles.alert_explainer.gate_signal` (one gate).

## 2026-12-07 decisions (Nile) applied, second set

Approved: `llm_roles.text_features.outcome_exit` (close of trading day 60 after entry),
`llm_roles.text_features.outcome_prices` (opens for all 95 names, adjusted as core_bars; fetched
to data/parquet/core_bars_open; a subset is refused), `llm_roles.event_classifier.going_concern_excerpt`
(the matched paragraph plus its section header). The classifier's over-limit rule was recorded
on the existing key `llm_roles.event_classifier.max_input_chars` (note), not a new
`over_limit` key: inputs over 60,000 characters are skipped and counted as over_limit, never
cut; run_v2_nodes writes the counts to skip_counts.json.

13. **`evaluation.control_ic_sign`: which change score is the TF-IDF control compared
    against?** Rule approved: copy that score's sign from `evaluation.text_features_ic_sign`.
    The control has two columns (sim_change_risk_factors, sim_change_mdna) and three LLM
    fields are change scores with different signs. Still pending.
    - guidance_change (+1)
    - customer_concentration_change (-1)
    - tone_change (+1)
14. **Going-concern excerpt, Claude's reading, for sign-off:**
    - "section header" = the last Item heading line before the paragraph (e.g. "PART II -
      ITEM 7. Management's Discussion ..."), not a sub-heading inside the Item
    - several matching paragraphs in one filing: each is shown, under its own header
    - no Item heading before the paragraph: skipped and counted as section_header_missing

## 2026-12-07 decisions (Nile) on 13-16

13. Answered: `evaluation.control_ic_sign` = -1. The control measures how much the text changed,
    not which way; sign from Lazy Prices (+1 similarity, -1 distance). Both columns are stored
    as 1 - cosine (a distance). New key `evaluation.control_baseline_features` (approved):
    guidance_change, customer_concentration_change, tone_change, each reported next to the
    control's IC (`tc.analysis.text_ic.baseline_table`). No residualized IC added.
14. Answered: header and multi-paragraph readings confirmed; identical paragraphs in a filing
    are shown once; no Item heading = kept under `llm_roles.event_classifier.missing_header_label`
    ("Section unknown", new approved key), counted as section_header_missing in skip_counts.json.
15. 10-K/10-Q going-concern events wired into event_classifier (separate commit).
16. Commits under Nile's name and email.

## 2026-12-08 items 20-26 (Nile)

Register keys added: `llm_roles.event_classifier.going_concern_labels` (pending, 22),
`llm_roles.event_classifier.excerpt_label` (confirm, 23), `llm_roles.text_features.outcome_sealed_overlap`
(pending, 24), `llm_roles.text_features.outcome_incomplete` (pending, 25),
`llm_roles.text_features.ic_min_cross_section` (pending, 26). No existing key covered any of them.
Options are in the register and on the decision sheet, in no order of preference.

20. gpt-oss-120b output limit: yes, under vLLM the reasoning tokens count against max_tokens
    (llm_client.max_output_tokens = 1024). When the reasoning uses the whole limit, the reply has
    no content and finish_reason "length". The backend now records such a reply as empty, so it
    counts as an invalid answer (not_json) instead of stopping the job. MODEL=gptoss added to
    hpc/v2_nodes.sbatch; run_summary.json reports the invalid-answer rate per node for the job's
    model. Open:
    - gpt-oss reasoning effort is not sent; vLLM uses the model's default (medium). Not Nile's
      choice yet.
    - the job labels every revision "hf-<commit>-bf16"; gpt-oss's weights are MXFP4. The label
      enters the cache pin and node records.
    - vllm serve --max-model-len 16384: an input near max_input_chars (60,000 characters, an
      estimated 13,000-15,000 tokens) plus the prompt and 1,024 output tokens may exceed it; vLLM
      then refuses the request and the job stops. Not measured (no tokenizer installed).
21. HPC time limit: one job per model (MODEL=llama | qwen | gptoss); the other three additional
    models are not in the job. MAX_EVENTS caps a test job at the first N events (text_features
    by ticker, then filing date; then classifier events); run_summary.json reports events and LLM
    calls per hour. Model loading is not timed. Open: which events a test job takes (today the
    first N, all AAPL for N up to 40).
22-26. See the register notes for the counts. Found while counting 26: 2,921 of the 3,642
    text_features inputs are over max_input_chars (60,000 characters) and will be skipped as
    over_limit; 721 remain, 691 with an outcome.

## 2026-12-08 decisions (Nile) on 23-34

Approved and recorded: `llm_roles.text_features.outcome_sealed_overlap` (24),
`llm_roles.text_features.outcome_incomplete` (25), `llm_roles.event_classifier.excerpt_label` (23,
now read from the register), `models.gpt_oss_reasoning_effort` (32, medium, sent explicitly),
`hpc.test_sample` (31). The empty-reply change was accepted. 22 and 26 stay pending.
Added pending (30): `llm_roles.text_features.max_input_tokens`,
`llm_roles.event_classifier.max_input_tokens`. Revision label hf-<commit>-mxfp4 for gpt-oss (33);
jobs for llama31_8b, llama33_70b, llama4_scout (34) with the existing serving settings.

Open (Claude's reading, implemented, for Nile to confirm or change):
30a. The token limit counts the whole rendered prompt (system + user message with the
     documents, chat template applied, via vLLM /tokenize), not the documents alone; then
     max_model_len = the largest limit of the job's nodes + llm_client.max_output_tokens
     guarantees vLLM never refuses a request. Alternative: count the documents only (then
     max_model_len needs a margin for the template).
30b. A prompt over the token limit and an input over max_input_chars are both counted as
     over_limit; the node record keeps the token count, but skip_counts.json does not tell them
     apart.
31a. "The 5 longest inputs that fit within the limit": measured in characters against
     max_input_chars (the token limit is pending and needs the server's tokenizer).
31b. The evenly spaced events are taken over all events, including those a node will skip
     (over the limit, no prior-year filing): with N=50, 40 of the 55 events are skipped.
34.  Serving settings kept for the three new models (2 x H200, bf16, TP 2). Llama 3.1 8B needs
     one GPU, not two; Llama 4 Scout in bf16 is about 218 GB of weights on 282 GB of GPU memory,
     tight for the KV cache. Neither is changed without Nile.

## 2026-12-08 v2 "ready to submit" steps 1-14 (Nile)

Approved and recorded (by: nile, 2026-12-08): cleaned sentence diff (change_method,
near_duplicate_measure, near_duplicate_threshold 0.9); max_input_chars of both nodes retired;
max_input_tokens 31,488 for both nodes (no YaRN); llm_client.max_output_tokens_by_model
{gpt-oss-120b: 4096}; ic_min_cross_section 10; evaluation.skipped_tail_control_ic;
hpc.test_sample (run set, 5 longest, n_default 50); hpc.serving for llama, qwen, gptoss,
llama31_8b (1 x H200), llama33_70b; going_concern_labels and the role note. hpc.gres retired
(replaced by hpc.serving.<job>.gres).

Choices Claude made that the instructions did not cover, each a `confirm` key in the register
(each one is undone by changing that key):

1. `hpc.serving.llama4_scout` = 2 x H200. Claude cannot reach Torch (NYU login + Duo), so the
   --test-only check was not run. Run on the login node:

       sbatch --test-only --account=torch_pr_1393_tandon_advanced --partition=h200_tandon \
           --gres=gpu:h200:4 --cpus-per-task=16 --mem=128G --time=04:00:00 --wrap="hostname"

   Accepted ("Job ... to start at ..."): set the key to gpu:h200:4 and approve it. Rejected:
   approve it as is. Until then no Scout job file is rendered or submitted.
2. `llm_roles.text_features.cleanup_details`: how the table cut, near-duplicate pairing and the
   edited-line format work where the instruction left them open.
3. `models.training_cutoff`: per-model cutoffs from docs/overlay_v2_prereg.md (to verify on the
   model cards); Qwen2.5 states none, its release month 2024-09 is used (fewer years count).
4. `evaluation.incremental_ic_controls`: sim_change_mdna (sim_change_risk_factors is null for
   every 10-Q) and V1's composite score at the last month-end before the decision (the three
   V1 z-scores are not stored separately).
5. `evaluation.pass_rule_unit`: the pass rule is checked per (model, feature).
6. `hpc.token_count_host`: prompts are rendered and counted on the login node, in the vLLM
   container, once per bundle.
7. `llm_roles.event_classifier.going_concern_label_unit`: one label row per matching paragraph
   (44 in 37 filings); mixed-label filings are listed apart in the comparison.

Real scoring (scripts/score_run.py) reads 3-5 and refuses until they are approved; the stub dry
run reads them with `decisions.get(..., dry_run=True)` and lists them in its report.

Other notes:
- The local coverage report counts Llama 3.1/3.3/4 with the unsloth mirrors' tokenizer files
  (Meta's repositories are gated) and Llama 3.1 70B with the 8B files (same tokenizer and chat
  template). On Torch the counts come from the real snapshots inside the vLLM container, so the
  run set there can differ slightly; the job records vLLM's own count for every prompt
  (prompt_tokens_server) and run_summary.json reports how many differ.
- gpt-oss: vLLM may render its prompt with the Harmony format rather than the Hugging Face chat
  template; the difference is caught by the same server count.
- Added dependencies: matplotlib (report charts), transformers (dev group: local token counts).

## Deferred equity LLM work (resume after this task)

Nile 2026-12-08 stopped the v2 "ready to submit" task to start the LangGraph / sleeves task.
Approved and recorded before stopping: token counting grouped by tokenizer file hash with the
chat-template overhead measured once per model (hpc.token_count_method); Llama 4 Scout 2 x H200
for now (hpc.serving.llama4_scout); Qwen training cutoff 2024-09 (models.training_cutoff);
incremental-IC controls per form plus V1's composite (evaluation.incremental_ic_controls);
verdict from models.primary, passes vs chance reported (evaluation.pass_rule_unit;
evaluation.chance_pass_method is confirm).

Deferred steps of that task, in order:
- Step 4: coverage report (scripts/token_coverage.py is written; local counts for all six
  models are in data/v2_nodes/prompts/prompt_tokens.csv). Preliminary (two models):
  text_features 3,130 run / 512 skipped at 31,488; event_classifier 135 / 0.
- Step 6: test-job sample spread (code done; report the spread from the counts).
- Step 10: stub end-to-end dry run.
- Step 11: scripts/score_run.py run on the dry run; control-only IC (scripts/score_control.py).
- Step 12: scripts/make_report.py from the dry run and the control-only results.
- Step 14: wrap-up (sheet, tests, bundle, report).

Token-count speed-up, measured 2026-12-08 on the laptop: on 400 sampled prompts, grouped
counting (one encode per distinct tokenizer + per-model overhead, 50 full-render checks per
model) took 146 s vs 98 s for a full render of every model (0.67x: slower at that size,
dominated by the checks); counts identical. On the full 3,777 prompts the three Llama models
took 163 s together; no clean full-render timing to compare.

## 2026-12-08 LangGraph, rules as configuration, universe sleeves (Nile)

Blocked: none of the Bloomberg files is on this laptop (reports/universe/audit.md). Every sleeve,
the combined book, the A vs B tables, the rule study and placebo on real data wait for them.
Tell Claude the path (USB or OneDrive folder) and it runs B1/B2 (loaders, return series), then
the experiments.

Confirm keys added (Claude's choices, each undone by changing the key):
- graph.regression_sample: the regression baseline's samples; the HY sample is synthetic
  (panel_H was never built).
- graph.run_state_store: RunStateStore kept as the run graph's resume store; the old
  orchestrator retired (section 3).
- sleeves.equity.tilt: the tilt formula w = index weight x max(0, 1 + clip(net / band, -1, 1)).
- sleeves.equity.max_tilt (2.0), sleeves.macro.max_position (1.0): pm_limits bounds.
- sleeves.combined.sleeve_net: a macro sleeve's net = mean of its instruments' nets.
- sleeves.combined.vol_window: 12 months for the vol target's trailing vol.
- Nile's own "(confirm)" values: sleeves.windows.hy, sleeves.windows.other,
  sleeves.benchmarks.spy_standin (SPXT), sleeves.benchmarks.sixty_forty (60/40 SPXT/LEGATRUH).
Pending: sleeves.equity.llm_answers (the Torch run whose answers version C reads).

Spec conflicts (reports/architecture/spec_compliance.md): size_only_shrinks switchable
(section 4) vs never enlarge (section 2); RunStateStore vs the orchestrator (section 3); equity
fit window 2016-2019 (section 5) vs book_builder.E.windows 2017-2019.
Not migrated to the graph (pre-existing): the V1 enhanced index, alloc and the v1 overlay.
Version C's active Auditor needs llm_roles.auditor and auditor.role_for_llm_cuts (pending).
- US rates sleeve added (Nile 2026-12-08, item 7): sleeves.return_series.us_rates,
  sleeves.macro.us_rates_carry, sleeves.benchmarks.us_rates (approved). Blocked like the others
  (no USGG/SOFR OIS file on this machine). The ladder's DV01 comes from par-bond duration; the
  futures' DV01 is unavailable.

## 2026-12-08: HY's weekly returns in monthly series (bug found by Claude; not Nile's choice)

`tc.experiments.books.monthly` compounds HY's weekly returns into months by decision date, so
HY's month-end row holds that month's realized return, while every other monthly series (the
macro and equity sleeves, SPY, 60/40) holds the next month's return. Check: HY's correlation
with SPY is -0.06 on the same label and 0.66 with HY shifted one month; HY's March 2020 loss sits
under 2020-03-31, SPY's under 2020-02-29. Affected: the combined book (each month adds HY's month
t to the others' month t+1, and its trailing-vol weights), its correlations and contributions,
and HY's monthly pass/fail row. Not affected: the HY sleeve's own weekly decisions and returns,
the HY placebo, HY B vs A1 (weekly). Pending key: sleeves.combined.hy_month (pending).
Options for which month a weekly return belongs to (each then labelled at the previous
month-end, as the monthly series are):
1. the month in which its holding week ends (decision date + 7 days); a week that would end in
   the sealed year keeps its decision month
2. the month of the holding week's first trading day (decision date + 3 days)
3. split across months pro rata by the holding week's trading days

Resolved 2026-12-08 (Nile, decision 1): sleeves.combined.hy_month approved: no week-to-month
convention; weekly weights held from the trade date on daily LF98TRUU returns, compounded by
calendar month (tc.experiments.books.hy_monthly).

## 2026-12-09: how exactly must an evidence quote match the input? (llm_roles.evidence_quote_match, pending)

gpt-oss-120b test job 26068506 (50-event sample + 5 longest): text_features 39 of 53 answers
invalid, 38 for quote_not_in_input. scripts/quote_diagnostic.py on the run (prompt hashes equal to
the cluster's on all 55): of 85 rejected quotes, 55 differ only in characters (gpt-oss writes
U+2011 non-breaking hyphens and U+202F narrow spaces; curly quotes, bullets, spacing), 4 join
verbatim pieces with "...", 26 change words (e.g. "Refer to Note 10" for the filing's "Note 8";
"material" for "significant"). Per answer: 15 valid as is, 18 rejected only for characters or
"...", 21 with a changed-wording quote. The other five models' test runs are still to come.
Options (the 21 changed-wording answers stay invalid under each):
1. word for word, as now
2. the same letters and digits in the same order (characters and spacing ignored)
3. as 2, plus verbatim pieces joined with "..." (each piece must match)

Update 2026-12-09 (all six test jobs, 26068506-11, same 55 events, prompt hashes equal on all):
text_features answers that parse, sorted by quotes only (schema problems not counted here),
word for word / characters or "..." only / changed words:

| model | word for word | characters or "..." only | changed words |
|---|---|---|---|
| gpt-oss-120b | 14 | 18 | 21 |
| llama-3.1-70b | 26 | 5 | 14 |
| llama-3.1-8b | 19 | 4 | 13 |
| llama-3.3-70b | 26 | 15 | 12 |
| llama-4-scout | 22 | 9 | 17 |
| qwen2.5-72b | 18 | 13 | 12 |

The gpt-oss count of 15 above was a miscount; it is 14. Character-only rejections occur in every
model, most in gpt-oss and Llama 3.3 70B.

## 2026-12-09: how strictly must an answer's JSON be read? (llm_roles.answer_parsing, pending)

Same six test jobs. Four models write most enum and bool fields as text ("0", "false") where the
schema needs the JSON numbers -1/0/1 and true/false (tc.agents.llm_nodes.parse_answer: Literal
enum, StrictBool), so the answer is rejected as schema. text_features answers rejected as schema
(of 53): llama-3.1-70b 42, llama-4-scout 46, qwen2.5-72b 39, llama-3.1-8b 29, gpt-oss-120b 1,
llama-3.3-70b 1. Valid answers in the runs: gpt-oss 14, llama-3.3-70b 25, llama-3.1-70b 1,
qwen2.5-72b 2, llama-3.1-8b 3, llama-4-scout 0.
Not JSON: llama-3.1-70b 8 (7 cut off at max_output_tokens 1,024), qwen2.5-72b 10 (all cut off),
llama-3.1-8b 17 (13 cut off), llama-4-scout 5 (4 with text around the JSON, e.g. "Here is the
JSON object ..."). The output limit (llm_client.max_output_tokens, approved 1,024) is not changed.
Options:
1. strict, as now
2. also accept exactly "-1", "0", "1", "true", "false" written as text; nothing else converted
3. as 2, plus take the one JSON object out of text around it
Resolved 2026-12-09 (Nile): both keys approved, option 3 each.
- llm_roles.evidence_quote_match = letters_digits_ellipsis, each "..." piece at least 20 letters
  and digits, pieces in the quote's order. Claude's reading of "every word must match": the quote's
  words (runs of letters and digits, NFKC, lower case) must occur as a whole-word sequence, so a
  quote cannot start or end mid-word; case is ignored.
- llm_roles.answer_parsing = text_values_and_extract: exactly "-1"/"0"/"1"/"true"/"false" as text
  are converted; the JSON object is taken out of surrounding text only when the reply holds
  exactly one JSON object and no other brace (two or more: several_json_objects).
- evaluation.strict_validity_report (new, approved): the share valid under word-for-word quotes
  and strict JSON is reported per model and node next to the results (node records valid_strict,
  run_summary.json valid_strict / valid_strict_rate, tc.analysis.scoring.rates).
- Integrity: set after test jobs 26068506-11, before any scoring, on format failures only; applies
  identically to all models.

Test jobs re-checked under the new rules (scripts/quote_diagnostic.py; quotes against the whole
user message), text_features valid of 53, new rules / strict:
gpt-oss-120b 31 / 14, llama-3.3-70b 41 / 25, llama-4-scout 32 / 0, qwen2.5-72b 31 / 2,
llama-3.1-70b 30 / 1, llama-3.1-8b 23 / 3. The strict counts equal the cluster's own counts.
Still invalid: changed-wording quotes (12-22 per model), cut-off replies (llama-3.1-8b 17 not JSON,
qwen2.5-72b 10, llama-3.1-70b 8, llama-4-scout 3), one several_json_objects (llama-4-scout).

Found while testing (pre-existing, not changed): an integer enum field also accepts true/false
(read as 1/0) and 0.0 / 1.0 (pydantic's default Literal check). No valid answer in the six test
runs relies on it.
Closed 2026-12-09 (Nile, final touches 1): integer enum fields take JSON integers or the exact
text forms only; true/false and decimals are rejected. Test-run counts unchanged.
## 2026-12-09: 2,048 output tokens do not fit Qwen2.5-72B's context (llm_client.qwen_output_fit, pending)

Final touches step 2 (llm_client.max_output_tokens = 2,048, gpt-oss-120b stays 4,096) stopped
before any change. Qwen2.5-72B's native context is 32,768 tokens (no YaRN). With 2,048 output
tokens, the input limit 31,488 gives 33,536 (step 3's formula), and the run set's longest Qwen
prompt (31,455, local count) gives 33,503 (the current per-job rule): vLLM refuses a
--max-model-len above the model's context. Every other model has room (Llama 3.1/3.3 and gpt-oss
131,072; Scout more).
Output tokens of valid replies in the test jobs (register rules), text_features:

| model | valid | median | p90 | max | replies cut at the limit |
|---|---|---|---|---|---|
| gpt-oss-120b (limit 4,096) | 31 | 1,260 | 1,763 | 2,194 | 0 |
| llama-3.3-70b | 41 | 249 | 373 | 954 | 0 |
| llama-3.1-70b | 30 | 228 | 402 | 956 | 7 |
| llama-4-scout | 32 | 339 | 524 | 779 | 1 |
| qwen2.5-72b | 31 | 333 | 588 | 732 | 10 |
| llama-3.1-8b | 23 | 389 | 815 | 862 | 13 |

event_classifier (2 events per model): every valid reply under 400 tokens.
Also for step 3: the approved rule (llm_roles.text_features.max_input_tokens note) sets each job's
--max-model-len to its highest prompt count over the run set + its output limit; step 3 asks for
31,488 + the output limit. Which one the bundle check enforces is Nile's call.
Options:
1. Qwen2.5-72B keeps 1,024 output tokens; every other model 2,048 (gpt-oss-120b 4,096)
2. lower max_input_tokens for every model to 30,464 (32,768 - 2,048 - 256); fewer events run
3. Qwen2.5-72B with YaRN rope scaling past 32,768 tokens
Resolved 2026-12-09 (Nile): option 1. llm_client.max_output_tokens = 2,048 (Llama 3.1 70B, Llama
3.1 8B, Llama 3.3 70B, Llama 4 Scout); max_output_tokens_by_model {gpt-oss-120b: 4096,
qwen2.5-72b: 1024}. Each model's cut-off rate is reported next to its results
(tc.analysis.scoring.rates: cut_off, cut_off_rate per model and node). Step 3 rule: each job's
--max-model-len = the largest node max_input_tokens (31,488) + that model's output limit; the
bundle build fails if a job is over its model's native context.
## 2026-12-09: register keys the full run and score_run read (final touches 4)

Traced every decisions.get during: a stub run of run_v2_nodes.py (both nodes), run_v2_nodes.py
--check for llama-3.3-70b (vLLM backend settings), scripts/render_sbatch.py (job files), and
scripts/score_run.py on the stub dry run. 65 distinct keys; none is pending or confirm.
Confirm keys the code does not read but that describe what the full run does:
- llm_roles.text_features.cleanup_details: the cleaned-diff details in every text_features prompt
- hpc.token_count_host: prompts counted on the login node in the vLLM container
Not on this path: llm_roles.event_classifier.going_concern_label_unit (confirm; read only by
scripts/compare_going_concern.py). Nothing approved here.