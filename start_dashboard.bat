@echo off
REM Local dashboard for the Agentic AI project. Opens http://localhost:8601
cd /d "%~dp0"
set LANGSMITH_TRACING=
set LANGCHAIN_TRACING_V2=
start "" http://localhost:8601
uv run --extra app streamlit run app\Home.py
