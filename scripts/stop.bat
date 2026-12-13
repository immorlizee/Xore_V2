@echo off
chcp 65001 >nul
echo Stopping Xore_V2 ...
taskkill /FI "WINDOWTITLE eq Xore_V2 Backend*" /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq Xore_V2 Desktop*" /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq Xore_V2 Frontend*" /F >nul 2>&1

REM Fallback: kill whatever still listens on our two dev ports.
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /R /C:"TCP.*:8000 .*LISTENING"') do taskkill /PID %%p /F >nul 2>&1
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /R /C:"TCP.*:5173 .*LISTENING"') do taskkill /PID %%p /F >nul 2>&1

REM Close ONLY our Electron processes (path contains Xore_V2), never other
REM Electron apps such as the WorkBuddy desktop client.
powershell -NoProfile -NonInteractive -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'electron.exe' -and $_.CommandLine -like '*Xore_V2*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1
echo Done.
