@echo off
chcp 65001 >nul
setlocal
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
set "IOT_BROKER_PORT=8883"
set "IOT_TLS_ENABLED=1"
set "IOT_TLS_CA=%ROOT%\config\certs\ca.crt"
set "IOT_MQTT_USERNAME=iot_subscriber"
set "IOT_MQTT_PASSWORD=IotSub#2026"
call "%~dp0run_subscriber.cmd" %*
