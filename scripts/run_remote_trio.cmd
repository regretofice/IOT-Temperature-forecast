@echo off
chcp 65001 >nul
setlocal
set "BROKER_IP=%~1"
if not defined BROKER_IP set /p "BROKER_IP=Enter the Broker computer's LAN IPv4 address: "
if not defined BROKER_IP (
  echo ERROR: Broker IP is required.
  pause
  exit /b 1
)
set "BROKER_IP=%BROKER_IP: =%"
cd /d "%~dp0.."
echo [IoT] Broker: %BROKER_IP%:1883
echo [IoT] Syncing Python environment once before launching three role windows ...
uv sync --locked
if errorlevel 1 (
  echo Dependency sync failed. Check that uv and network are available.
  pause
  exit /b 1
)
start "IoT Analysis - %BROKER_IP%" cmd /k ""%~dp0run_analysis.cmd" "%BROKER_IP%""
start "IoT Subscriber - %BROKER_IP%" cmd /k ""%~dp0run_subscriber.cmd" "%BROKER_IP%""
start "IoT Publisher - %BROKER_IP%" cmd /k ""%~dp0run_publisher.cmd" "%BROKER_IP%""
echo Three role windows launched. Keep all three windows open during the demo.
endlocal
exit /b 0
