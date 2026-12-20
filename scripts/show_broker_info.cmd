@echo off
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0configure_broker_lan.ps1" -Status
if /i not "%~1"=="nopause" pause
exit /b %errorlevel%
