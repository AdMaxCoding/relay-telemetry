@echo off
setlocal
cd /d "%~dp0"
if not defined RELAY_PORT set "RELAY_PORT=8000"
docker compose version >nul 2>&1
if errorlevel 1 goto docker
docker info >nul 2>&1
if errorlevel 1 goto docker
echo Starting Relay. The first build downloads the dependencies.
docker compose up --build -d --wait
if errorlevel 1 goto failed
start "" "http://127.0.0.1:%RELAY_PORT%/"
echo Relay is running at http://127.0.0.1:%RELAY_PORT%/
echo To stop it, double-click Stop-Relay.cmd.
pause
exit /b 0
:docker
echo Start Docker Desktop with Linux containers, then try again.
echo For a native installation see README.md.
pause
exit /b 1
:failed
echo Startup failed. Here are the latest logs.
docker compose logs --tail 30
echo If port 8000 is busy, see README.md.
pause
exit /b 1
