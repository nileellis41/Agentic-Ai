import os

import streamlit as st
from _common import PATHS, page

from tc.app_data import bloomberg_status, book_status, freeze_status
from tc.control.graph import TRACING_ENV

page("Data & freeze", "Is everything in place before the books run?")

fz = freeze_status(PATHS)
st.subheader("Pre-registration")
if not fz["frozen"]:
    st.info("Not frozen as a whole. Books freeze one at a time (table below).")
elif fz["matches"]:
    st.success("Frozen, and the document still matches its recorded hash.")
else:
    st.error("Frozen, but the document no longer matches its recorded hash. Scoring will refuse "
             "to run.")
st.caption(f"docs/portfolio_prereg.md sha256: `{fz['prereg_sha']}`")

st.subheader("Books")
st.dataframe(book_status(PATHS).to_pandas(), hide_index=True)
st.caption("Each book freezes on its own (`scripts/run_book.py freeze --book X`), so E and O do "
           "not wait for the Bloomberg pull; H does. A run refuses if any frozen input changed.")

st.subheader("Bloomberg terminal exports")
bbg = bloomberg_status(PATHS)
st.dataframe(bbg.to_pandas(), hide_index=True)
st.caption(f"Folder: `{PATHS.bloomberg}`. Format: CSV with columns `date,value`. "
           "See VIP/TODO_2026-12-07_bloomberg_terminal.md.")

st.subheader("Privacy checks")
on = [k for k in TRACING_ENV if os.environ.get(k, "").strip().lower() in ("1", "true", "yes")]
if on:
    st.error(f"LangSmith tracing is ON via {on}. Graph runs will refuse to start.")
else:
    st.success("LangSmith tracing is off. The app runs on localhost with usage stats off.")
