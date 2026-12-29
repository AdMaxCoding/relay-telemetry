@echo off
setlocal
cd /d "%~dp0"
docker compose down
if errorlevel 1 (echo Stop failed. Check Docker Desktop.) else (echo Stopped Relay. Your recordings and history are saved.)
pause
