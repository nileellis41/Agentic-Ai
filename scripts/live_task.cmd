@echo off
rem Live window job for Windows Task Scheduler. One argument: score | consensus | settle.
rem Output is appended to reports\live\task.log. Times are the machine's clock (US Eastern).
rem From 2026-11-12 the live agent is Qwen3-235B-2507 through OpenRouter (user's choice: about
rem 20x cheaper than Claude Sonnet 4.6; lower backtest IC accepted). Records before that are
rem Claude; every score line carries its model, so analyses must split by it.
rem OPENROUTER_API_KEY lives in ..\.env; the project .env is read second and wins on overlap.
cd /d "%~dp0.."
set UV=C:\Users\nilee\.local\bin\uv.exe
set LIVE_CONFIG=config\qwen3-235b-2507.yaml
if not exist reports\live mkdir reports\live
echo ===== %date% %time% %1 >> reports\live\task.log
if "%1"=="score" "%UV%" run --env-file ..\.env --env-file .env python scripts\live_score.py --config %LIVE_CONFIG% --consensus-dir config --consensus-only >> reports\live\task.log 2>&1
if "%1"=="consensus" "%UV%" run --env-file .env python scripts\live_consensus.py --next-session >> reports\live\task.log 2>&1
if "%1"=="settle" "%UV%" run --env-file .env python scripts\live_settle.py >> reports\live\task.log 2>&1
echo exit %errorlevel% >> reports\live\task.log
