@echo off
rem Live window job for Windows Task Scheduler. One argument: score | consensus | settle.
rem Output is appended to reports\live\task.log. Times are the machine's clock (US Eastern).
cd /d "%~dp0.."
set UV=C:\Users\nilee\.local\bin\uv.exe
if not exist reports\live mkdir reports\live
echo ===== %date% %time% %1 >> reports\live\task.log
if "%1"=="score" "%UV%" run --env-file .env python scripts\live_score.py --consensus-dir config --consensus-only >> reports\live\task.log 2>&1
if "%1"=="consensus" "%UV%" run --env-file .env python scripts\live_consensus.py --next-session >> reports\live\task.log 2>&1
if "%1"=="settle" "%UV%" run --env-file .env python scripts\live_settle.py >> reports\live\task.log 2>&1
echo exit %errorlevel% >> reports\live\task.log
