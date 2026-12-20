@echo off
chcp 65001 >nul
cd /d "%~dp0.."
net session >nul 2>&1
if errorlevel 1 (
  echo ERROR: Administrator rights are required.
  echo Right-click restore_broker_local.cmd and choose "Run as administrator".
  echo.
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0configure_broker_lan.ps1" -Restore
set "RC=%errorlevel%"
echo.
pause
exit /b %RC%
