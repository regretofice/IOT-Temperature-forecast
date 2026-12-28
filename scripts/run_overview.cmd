@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
echo [IoT] Starting overview on http://localhost:8504 ...
uv sync --locked
if errorlevel 1 (
  echo Dependency sync failed. Check that uv and network are available.
  pause
  exit /b 1
)
if not defined IOT_NO_BROWSER start "" /b ".venv\Scripts\python.exe" scripts\open_overview.py
".venv\Scripts\python.exe" -m streamlit run apps\overview.py --server.address 127.0.0.1 --server.port 8504 --server.headless true
if errorlevel 1 pause
