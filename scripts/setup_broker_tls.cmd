@echo off
chcp 65001 >nul
cd /d "%~dp0.."
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_broker_tls.ps1"
set "RC=%errorlevel%"
echo.
pause
exit /b %RC%
