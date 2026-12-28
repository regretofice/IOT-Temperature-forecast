@echo off
setlocal
cd /d "%~dp0.."
set "PYTHONUTF8=1"
if not "%~1"=="" set "IOT_BROKER_HOST=%~1"
uv sync --locked
if errorlevel 1 (
  echo Install uv and check the network connection.
  pause
  exit /b 1
)
rem Use the synchronized environment once. Each role runs in a separate process.
start "Qinghe - analysis" ".venv\Scripts\python.exe" -m streamlit run apps\analysis.py --server.address 127.0.0.1 --server.port 8503 --server.headless true
start "Qinghe - subscriber" ".venv\Scripts\python.exe" -m streamlit run apps\subscriber.py --server.address 127.0.0.1 --server.port 8502 --server.headless true
start "Qinghe - publisher" ".venv\Scripts\python.exe" -m streamlit run apps\publisher.py --server.address 127.0.0.1 --server.port 8501 --server.headless true
echo [Qinghe] Overview: http://127.0.0.1:8504
if not defined IOT_NO_BROWSER start "" /b ".venv\Scripts\python.exe" scripts\open_overview.py
".venv\Scripts\python.exe" -m streamlit run apps\overview.py --server.address 127.0.0.1 --server.port 8504 --server.headless true
if errorlevel 1 pause
