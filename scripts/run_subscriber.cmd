@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
set "BROKER_HOST=%~1"
if "%BROKER_HOST%"=="" set "BROKER_HOST=127.0.0.1"
set "IOT_BROKER_HOST=%BROKER_HOST%"
set "BROKER_PORT=1883"
if defined IOT_BROKER_PORT set "BROKER_PORT=%IOT_BROKER_PORT%"
if not defined IOT_BROKER_PORT set "IOT_BROKER_PORT=1883"
rem First-run telemetry prompt blocks server startup; keep it disabled without waiting for Email input.
if not exist "%USERPROFILE%\.streamlit\credentials.toml" (
  if not exist "%USERPROFILE%\.streamlit" mkdir "%USERPROFILE%\.streamlit"
  > "%USERPROFILE%\.streamlit\credentials.toml" echo [general]
  >> "%USERPROFILE%\.streamlit\credentials.toml" echo email = ""
)
echo [IoT] Starting subscriber on http://localhost:8502 with Broker %BROKER_HOST%:%BROKER_PORT% ...
uv sync --locked
if errorlevel 1 (
  echo Dependency sync failed. Check that uv and network are available.
  pause
  exit /b 1
)
uv run --locked streamlit run apps\subscriber.py --server.address 127.0.0.1 --server.port 8502 --server.headless false --browser.gatherUsageStats false
if errorlevel 1 pause
