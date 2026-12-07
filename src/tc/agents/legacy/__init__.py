"""Legacy agents, kept only so earlier results can be reproduced. Nothing here is in the graph.

- llm_risk: the LLM Risk Manager of docs/agents_v2.md section 8. Retired 2026-12-07 (Nile): the
  LLM chose the share of the PM's size to keep, i.e. it set size, against the approved
  architecture.llm_sets_size_or_timing = false. Replaced by the LLM role v2 nodes
  (tc.agents.llm_nodes) and the rule-based Risk Manager actions (tc.agents.risk_actions).
- macro_context: the point-in-time macro inputs of that node (only it used them).
Their register keys, llm_risk.*, are status: retired; no live code reads them.
"""
