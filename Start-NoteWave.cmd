@echo off
setlocal
cd /d "%~dp0"
set "HF_HOME=%CD%\models"
set "NEXT_TELEMETRY_DISABLED=1"
set "ANONYMIZED_TELEMETRY=False"
set "TEMP=%CD%\tmp"
set "TMP=%TEMP%"
if not exist tmp mkdir tmp
if not exist .venv\Scripts\python.exe (
    echo Python environment missing. See README.md for setup.
    pause
    exit /b 1
)
start "NoteWave API" /D "%CD%\backend" "%CD%\.venv\Scripts\python.exe" -m uvicorn main:app --host 127.0.0.1 --port 8000
start "NoteWave web" /D "%CD%\frontend" cmd /k npm.cmd run dev -- --hostname 127.0.0.1
powershell -NoProfile -Command "for ($i=0; $i -lt 60; $i++) { try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:8000/api/health | Out-Null; Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 http://127.0.0.1:3000 | Out-Null; Start-Process 'http://127.0.0.1:3000'; exit } catch { Start-Sleep 1 } }"
echo If the browser did not open, check both windows and visit http://127.0.0.1:3000
