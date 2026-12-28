@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
rem First-run telemetry prompt blocks server startup; keep it disabled without waiting for Email input.
if not exist "%USERPROFILE%\.streamlit\credentials.toml" (
  if not exist "%USERPROFILE%\.streamlit" mkdir "%USERPROFILE%\.streamlit"
  > "%USERPROFILE%\.streamlit\credentials.toml" echo [general]
  >> "%USERPROFILE%\.streamlit\credentials.toml" echo email = ""
)
echo [IoT] Starting overview on http://localhost:8504 ...
uv sync --locked
if errorlevel 1 (
  echo Dependency sync failed. Check that uv and network are available.
  pause
  exit /b 1
)
uv run --locked streamlit run apps\overview.py --server.address 127.0.0.1 --server.port 8504 --server.headless false --browser.gatherUsageStats false
if errorlevel 1 pause
