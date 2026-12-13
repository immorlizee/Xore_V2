@echo off
chcp 65001 >nul
title Xore_V2 Launcher
setlocal enabledelayedexpansion

set "ROOT=%~dp0.."
set "MODE=%~1"

echo Starting Xore_V2 ...
echo.

REM ---- backend (FastAPI :8000 serves API + built SPA + /admin) ----
cd /d "%ROOT%\backend"
if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] backend\.venv not found - install Python deps first.
  pause
  exit /b 1
)
start "Xore_V2 Backend" /MIN cmd /c ".venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"

REM ---- wait until backend is healthy before opening any window ----
set /a n=0
:WAIT
curl -s -o nul --max-time 1 http://127.0.0.1:8000/health >nul 2>&1
if not errorlevel 1 goto READY
set /a n+=1
if !n! GEQ 20 (
  echo [WARN] backend did not become healthy in 20s, continuing anyway
  goto READY
)
ping -n 2 127.0.0.1 >nul
goto WAIT

:READY
if /I "%MODE%"=="dev" goto DEV

REM ---- delivered form: Electron desktop shell (loads :8000) ----
cd /d "%ROOT%\desktop"
REM WorkBuddy CLI sessions may inject ELECTRON_RUN_AS_NODE / NODE_OPTIONS;
REM clear them so the desktop shell starts as a real Electron app.
set "ELECTRON_RUN_AS_NODE="
set "NODE_OPTIONS="
if exist "node_modules\electron\dist\electron.exe" (
  start "Xore_V2 Desktop" cmd /c "node_modules\electron\dist\electron.exe ."
  echo   Desktop    : Electron window started
) else (
  echo   Desktop    : Electron not installed; open http://127.0.0.1:8000 in a browser
  echo                install with: cd desktop ^&^& npm install
)
goto INFO

:DEV
cd /d "%ROOT%\desktop\frontend"
start "Xore_V2 Frontend" cmd /c "npm run dev"

:INFO
echo.
echo   Backend API : http://127.0.0.1:8000/health
echo   Frontend SPA: http://127.0.0.1:8000
echo   Middleware  : http://127.0.0.1:8000/admin  (independent browser page)
if /I "%MODE%"=="dev" echo   Vite dev    : http://127.0.0.1:5173  (hot reload)
echo.
echo   Stop: scripts\stop.bat      Dev mode: scripts\start.bat dev
echo.
pause
