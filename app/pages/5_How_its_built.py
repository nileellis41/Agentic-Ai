import streamlit as st
from _common import PATHS, page

page("How it's built", "Every quantitative step in the portfolios, what it did to the results, "
     "and the options for the next version.")
for title, rel in (("LLM risk overlay: first results", "reports/portfolio/overlay_report.md"),
                   ("LLM risk overlay: pre-registration", "docs/overlay_prereg.md"),
                   ("FX and commodities: would they help? (diagnostic)",
                    "reports/portfolio/diversifiers_report.md"),
                   ("Stock-picking v2 (enhanced index): results",
                    "reports/portfolio/enhanced_index_report.md"),
                   ("Quant techniques and stock selection options",
                    "reports/portfolio/quant_techniques.md"),
                   ("First results report", "reports/portfolio/core_books_report.md"),
                   ("Testing map", "docs/testing_map.md")):
    f = PATHS.root / rel
    with st.expander(title, expanded=title.startswith("LLM risk overlay: first")):
        st.markdown(f.read_text(encoding="utf-8") if f.exists() else f"`{rel}` not written yet")
        st.caption(f"File: `{rel}`")
