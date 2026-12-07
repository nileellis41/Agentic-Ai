import json

import altair as alt
import polars as pl
import streamlit as st
from _common import PATHS, SERIES, page

from tc.app_data import agent_run_files, agent_runs_table, llm_index, load_agent_runs

page("LLM", "What the models did: the agentic analyst's step-by-step runs and every logged call.")
st.info("These are outputs of the EARLIER research arms (3-16 Nov 2026: news scoring, "
        "the Claude analyst, the six-model comparison). The new LLM risk manager has not "
        "been run: the portfolios come first.", icon=":material/history:")

tab_runs, tab_calls = st.tabs(["Agent runs (step by step)", "All LLM calls"])

with tab_runs:
    files = agent_run_files(PATHS)
    if not files:
        st.info("No agent run logs found in reports/.")
    else:
        f = st.selectbox("Run log", files, format_func=lambda p: p.stem.replace("_runs", ""))
        runs = load_agent_runs(f)
        table = agent_runs_table(runs)
        st.caption(f"{table.height} runs. Pick one to replay it.")
        picked = st.dataframe(table.to_pandas(), width="stretch", hide_index=True,
                              on_select="rerun", selection_mode="single-row", height=240)
        i = picked.selection.rows[0] if picked.selection.rows else 0
        run = runs[i]
        out = run.get("output") or {}
        st.subheader(f"{run.get('symbol')} at {run.get('decision_ts')}")
        st.caption(f"Model: {run.get('model_version')}")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Score", out.get("score", "n/a"))
        c2.metric("Confidence", out.get("confidence", "n/a"))
        c3.metric("Steps", run.get("steps"))
        c4.metric("Tool calls", len(run.get("tool_calls") or []))
        if run.get("failure"):
            st.error(f"Failure: {run['failure']}")
        tools = run.get("tool_calls") or []
        if tools:
            st.markdown("**Tool calls, in the order the model chose them**")
            st.dataframe(pl.DataFrame(tools).to_pandas(), hide_index=True,
                         width="stretch")
        st.markdown("**Transcript**")
        for m in run.get("transcript") or []:
            role = m.get("role", "?")
            content = m.get("content")
            text = content if isinstance(content, str) else json.dumps(content, indent=1)
            avatar = {"system": ":material/settings:", "user": ":material/database:",
                      "assistant": ":material/smart_toy:", "tool": ":material/build:"}.get(role)
            with st.chat_message("assistant" if role == "assistant" else "user", avatar=avatar):
                st.caption(role)
                st.text(text if len(text) < 6000 else text[:6000] + "\n... (truncated)")
        with st.expander("Final output (validated JSON)"):
            st.json(out)

with tab_calls:
    if st.button("Rebuild index"):
        llm_index(PATHS, rebuild=True)
    with st.spinner("Indexing the LLM cache (first time only)..."):
        idx = llm_index(PATHS)
    if idx.is_empty():
        st.info("No cached LLM calls.")
    else:
        st.caption("Prompts are stored as a hash only (rule 4); outputs and tokens are stored "
                   "in full. Cache hits were replayed, not re-billed.")
        models = idx["model"].unique().sort().to_list()
        sel = st.multiselect("Models", models, default=models)
        view = idx.filter(pl.col("model").is_in(sel))
        by_model = view.group_by("model").agg(
            pl.len().alias("calls"), pl.col("input_tokens").sum(), pl.col("output_tokens").sum(),
            pl.col("fetched_at").min().alias("first"), pl.col("fetched_at").max().alias("last"),
        ).sort("calls", descending=True)
        chart = alt.Chart(by_model.to_pandas()).mark_bar(
            cornerRadiusEnd=4, color=SERIES[0], height=14).encode(
            y=alt.Y("model:N", sort="-x", title=None), x=alt.X("calls:Q", title="calls"),
            tooltip=["model", "calls", "input_tokens", "output_tokens"],
        ).properties(title="Calls per model", height=28 * by_model.height + 40)
        st.altair_chart(chart, width="stretch")
        st.dataframe(by_model.to_pandas(), hide_index=True, width="stretch")
        show = view.sort("fetched_at", descending=True).select(
            "fetched_at", "model", "input_tokens", "output_tokens", "finish_reason",
            pl.col("text").str.slice(0, 160).alias("output (start)"), "key")
        picked = st.dataframe(show.head(2000).to_pandas(), hide_index=True,
                              width="stretch", on_select="rerun",
                              selection_mode="single-row", height=300)
        if picked.selection.rows:
            key = show.row(picked.selection.rows[0], named=True)["key"]
            row = idx.filter(pl.col("key") == key).row(0, named=True)
            st.markdown(f"**{row['model']}**, {row['settings']}")
            st.code(row["text"] or "", language="json")
