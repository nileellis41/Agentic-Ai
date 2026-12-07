import json

import polars as pl
import streamlit as st
from _common import BOOK_NAMES, PATHS, demo_banner, evidence_chart, graph_dot, page

from tc.app_data import load_traces
from tc.control.trace import evidence_table

page("Process", "Every step the graph took for one event or week, and why.")

traces = load_traces(PATHS)
if traces.is_empty():
    st.info("No graph runs logged yet. Run `uv run python scripts/app_demo_traces.py` to see the "
            "layout with synthetic events.", icon=":material/hourglass_empty:")
    st.stop()

c1, c2, c3 = st.columns(3)
run_id = c1.selectbox("Run", traces["run_id"].unique().sort().to_list())
run = traces.filter(pl.col("run_id") == run_id)
book = c2.selectbox("Book", run["book"].unique().sort().to_list(),
                    format_func=lambda b: BOOK_NAMES.get(b, b))
rules = c3.selectbox("Rules switched off", run.filter(pl.col("book") == book)["rules_off"]
                     .unique().sort().to_list(), format_func=lambda r: r or "none (all on)")
demo_banner(run["is_demo"].any())
rows = run.filter((pl.col("book") == book) & (pl.col("rules_off") == rules)).sort("decision_ts")

st.subheader("Paths taken")
paths = rows.group_by("path").len().sort("len", descending=True)
st.dataframe(paths.rename({"path": "steps", "len": "count"}).to_pandas(), hide_index=True)

st.subheader("Events")
show = rows.select("event_id", "decision_ts", "gate_reason", "bull_score", "bear_score", "net",
                   "direction", "final_size", "no_trade")
picked = st.dataframe(show.to_pandas(), width="stretch", hide_index=True,
                      on_select="rerun", selection_mode="single-row", height=260)
sel = picked.selection.rows[0] if picked.selection.rows else 0
r = rows.row(sel, named=True)

st.subheader(f"{r['event_id']} at {r['decision_ts']:%Y-%m-%d %H:%M}")
visited = set(r["path"].split(">")) if r["path"] else set()
st.graphviz_chart(graph_dot(visited))

gate_state = ("not run" if r["gate_passed"] is None
              else "passed" if r["gate_passed"] else "failed")
st.markdown(f"**1. High-vol gate**: {gate_state}"
            f" ({r['gate_reason'] or 'gate switched off'})")
if r["bull_json"] is None:
    st.markdown(f"Stopped here: **{r['no_trade']}**. No agent ran.")
    st.stop()

cb, cr = st.columns(2)
for col, side, js, score in ((cb, "Bull", r["bull_json"], r["bull_score"]),
                             (cr, "Bear", r["bear_json"], r["bear_score"])):
    col.markdown(f"**2. {side}**: score {score:.3f}")
    ev = evidence_table(js)
    missing = json.loads(js)["missing"]
    if ev.is_empty():
        col.caption("No evidence present.")
    else:
        col.altair_chart(evidence_chart(ev, f"{side} evidence"), width="stretch")
        with col.expander("Table view"):
            st.dataframe(ev.to_pandas(), hide_index=True)
    if missing:
        col.caption(f"Missing (left out, not filled): {', '.join(missing)}")

st.markdown(f"**3. Portfolio Manager**: net {r['net']:+.3f} -> **{r['direction']}**, "
            f"requested size {r['requested_size']:.3f}  \n{r['pm_reason']}")
risk_note = "" if r["risk_size"] is None or r["requested_size"] is None or \
    r["risk_size"] == r["requested_size"] else " (cut by the Risk Manager)"
st.markdown(f"**4. Risk Manager**: size {r['risk_size'] if r['risk_size'] is not None else 0:.3f}"
            f"{risk_note}")
if r["m_contam"] is not None:
    st.markdown(f"**5. Auditor**: contamination multiplier {r['m_contam']:.2f}")
st.markdown(f"**Final size: {r['final_size']:.3f}**"
            + (f" (no trade: {r['no_trade']})" if r["no_trade"] else ""))
