@echo off
rem Starts Zuri_V: the backend and the frontend, each in its own window.
rem Double-click this file. Open the "Network" address the frontend window
rem prints (http://192.168.x.x:5173) on your phone. Close both windows to stop.

cd /d "%~dp0"

rem If another backend already holds port 7860, a new one can't start.
netstat -ano | findstr /r /c:":7860 .*LISTENING" >nul
if %errorlevel%==0 (
    echo Something is already running on port 7860, probably an older Zuri_V backend.
    echo Close that terminal window first, then run this file again.
    echo.
    pause
    exit /b 1
)

start "Zuri_V backend" cmd /k "cd backend && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 7860"
start "Zuri_V frontend" cmd /k "cd frontend && npm run phone"
