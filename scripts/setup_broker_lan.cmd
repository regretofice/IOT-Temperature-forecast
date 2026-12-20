@echo off
chcp 65001 >nul
cd /d "%~dp0.."
net session >nul 2>&1
if errorlevel 1 (
  echo ERROR: Administrator rights are required.
  echo Right-click setup_broker_lan.cmd and choose "Run as administrator".
  echo.
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0configure_broker_lan.ps1"
set "RC=%errorlevel%"
echo.
pause
exit /b %RC%
