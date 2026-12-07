# Continue: earnings event-vol arm (saved 2026-12-02)

Paste the block below into a new Claude Code session opened in `NYU/VIP/Agentic Ai`.

---

Continue the earnings event-vol arm of the Agentic AI project. Read `CLAUDE.md`, then the
"Newest: Earnings event-vol arm" section of `docs/session_handoff.md`, then these:

- `reports/event_vol/structures.md`: Step B (7 option structures, 256 policies fit on 2024).
  Null result: fitted policy -1.3%/trade on 2024 and -30.9%/trade on 2026 at 5% cost per leg,
  DSR 0.00. 2026 has been used for that policy family.
- `docs/event_vol_runup_prereg.md` and `reports/event_vol/runup.md`: Step C, the pre-earnings
  implied-vol run-up (pre-registered). Gate FAILED on 2024: best policy (15 sessions, hedged)
  -2.5%/trade at 5% cost, all policies about 0 before costs. Annualized IV rises 51-68 pts but
  total implied variance falls 15-37%, so the run-up is priced fairly. 2026 NOT scored and
  must stay untouched for this family (`scripts/ev_runup.py test` refuses).

Rule going forward: any new idea is written down first, fit on 2024 only, scored on 2026 once,
and every try is counted for the Deflated Sharpe. Never retune old ideas on 2026.

Open decision (ask me if I haven't answered it):
1. Real option costs. Alpaca has no historical quotes, even on the paid plan. Option: a free
   Theta Data account (1 year of EOD options with closing bid/ask, so 2026 only; needs the Java
   Theta Terminal running locally, and my OK as a new dependency). Or ask NYU library about
   WRDS OptionMetrics (listed as not subscribed in July 2024). Purpose now: put a measured number
   on "costs are the binding constraint" in the write-up; it cannot rescue Step C, which is
   ~0 before costs.
2. Or stop and write up the null result (Steps A, B and C together) as the event-vol finding:
   the options market prices earnings moves and the pre-earnings run-up efficiently, and the
   variance risk premium does not survive realistic costs in this sample. The LLM
   risk-manager ablation then has no profitable process to improve on; say so.

Keep APM and Agentic AI separate. LLM work uses the cheapest OpenRouter model, never Claude.
