@echo off
chcp 65001 >nul
setlocal
set "BROKER_IP=%~1"
if not defined BROKER_IP set "BROKER_IP=127.0.0.1"
echo [IoT] Secure MQTTS Broker: %BROKER_IP%:8883
if not exist "%~dp0..\config\certs\ca.crt" (
  echo ERROR: TLS material missing. Run scripts\setup_broker_tls.cmd first.
  pause
  exit /b 1
)
if not exist "%~dp0..\config\certs\server.crt" (
  echo ERROR: TLS material missing. Run scripts\setup_broker_tls.cmd first.
  pause
  exit /b 1
)
start "IoT Secure Analysis - %BROKER_IP%" cmd /k ""%~dp0run_secure_analysis.cmd" "%BROKER_IP%""
start "IoT Secure Subscriber - %BROKER_IP%" cmd /k ""%~dp0run_secure_subscriber.cmd" "%BROKER_IP%""
start "IoT Secure Publisher - %BROKER_IP%" cmd /k ""%~dp0run_secure_publisher.cmd" "%BROKER_IP%""
echo Three secure role windows launched.
endlocal
exit /b 0
