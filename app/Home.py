"""Agentic AI for Risk Management: local dashboard.

Run: uv run --extra app streamlit run app/Home.py
"""

import streamlit as st
from _common import PATHS, graph_dot, page

from tc.app_data import (
    BOOKS,
    VERSIONS,
    bloomberg_status,
    book_status,
    load_books,
    load_traces,
    run_summaries,
)

page("Agentic AI for Risk Management",
     "Quant portfolios first; the LLM enhances them later. "
     "Local only: nothing leaves this machine.")

status = book_status(PATHS)
books = load_books(PATHS)
traces = load_traces(PATHS)
bbg = bloomberg_status(PATHS)
real = traces.filter(~traces["is_demo"]) if not traces.is_empty() else traces

c1, c2, c3, c4 = st.columns(4)
c1.metric("Books frozen", f"{int(status['frozen'].sum())} of {status.height}")
c2.metric("Bloomberg files", f"{int(bbg['present'].sum())} of {bbg.height}")
c3.metric("Books with returns", books["book_id"].n_unique() if not books.is_empty() else 0)
c4.metric("Graph passes logged (real)", real.height)

st.subheader("The portfolios")
st.markdown("Each portfolio is tested in up to three versions, always in this order: "
            + "; ".join(f"**{label}** ({text.split('.')[0].lower()})"
                        for label, text in VERSIONS.values()) + ".")
for info in BOOKS.values():
    row = status.filter(status["portfolio"] == info["name"]).row(0, named=True)
    state = "results below" if row["frozen"] else "not run yet"
    with st.container(border=True):
        st.markdown(f"**{info['name']}** · {info['role']} · *{state}*")
        st.markdown(f"{info['holds']} {info['how']}")

st.subheader("Results so far")
res = run_summaries(PATHS)
if res.is_empty():
    st.caption("No book has run yet.")
else:
    st.caption("Sharpe = return above cash per unit of risk (higher is better). 'Passed its "
               "bar': v1 and the multi-asset book had to make money over cash after costs in "
               "2020-2024; v2 had to beat SPY on both return and Sharpe. The 95 stocks are "
               "today's index members, which flatters every stock book's past results: compare "
               "with 'Cap-weighted 95 (no signals)' to see what the signals themselves added. "
               "The LLM risk overlay on v2 has run (OpenRouter preview): it did not pass; see How it's built.")
    st.dataframe(res.to_pandas(), hide_index=True, width="stretch",
                 column_config={"ann_return": st.column_config.NumberColumn(
                                    "annual return", format="percent"),
                                "sharpe": st.column_config.NumberColumn(format="%.2f"),
                                "max_dd": st.column_config.NumberColumn(
                                    "max drawdown", format="percent")})

with st.expander("Testing map: how every test fits together", expanded=res.is_empty()):
    map_md = PATHS.root / "docs" / "testing_map.md"
    st.markdown(map_md.read_text(encoding="utf-8") if map_md.exists() else "missing")

st.subheader("How a decision is made")
st.graphviz_chart(graph_dot())
st.markdown(
    "- **High-vol gate**: trades only when VIX is high (and, for options, implied vol is rich vs "
    "history). A failed gate stops the event before any agent runs.\n"
    "- **Bull** and **Bear** build opposing cases from fixed, point-in-time evidence.\n"
    "- **Portfolio Manager** concludes from the two cases: direction and requested size.\n"
    "- **Risk Manager** may cut the size, never enlarge it. **Auditor** shrinks positions whose "
    "evidence came from an LLM that may have memorized the outcome (1.0 for quant evidence).\n"
    "- Every step's output is saved, so each position can be traced on the **Process** page.")

st.subheader("Pages")
st.markdown(
    "- **Portfolio**: equity curves, drawdowns and stats per book vs benchmarks.\n"
    "- **Process**: pick an event or week and see every step the graph took and why.\n"
    "- **LLM**: the agentic analyst's step-by-step runs (tool calls, transcript) and every "
    "logged LLM call.\n"
    "- **Data & freeze**: pre-registration hash, Bloomberg files, data status.")
