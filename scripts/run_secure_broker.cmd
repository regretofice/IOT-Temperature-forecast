@echo off
chcp 65001 >nul
cd /d "%~dp0.."
if not exist "config\certs\ca.crt" (
  echo ERROR: TLS material missing. Run scripts\setup_broker_tls.cmd first.
  pause
  exit /b 1
)
echo Starting secure Mosquitto on 127.0.0.1:8883 ...
"C:\Program Files\mosquitto\mosquitto.exe" -c config\mosquitto.secure.conf
if errorlevel 1 pause
