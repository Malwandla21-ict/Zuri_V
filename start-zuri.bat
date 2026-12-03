@echo off
rem Starts Zuri_V: the backend and the frontend, each in its own window.
rem Double-click this file. Open the "Network" address the frontend window
rem prints (http://192.168.x.x:5173) on your phone. Close both windows to stop.

cd /d "%~dp0"

start "Zuri_V backend" cmd /k "cd backend && .venv\Scripts\activate.bat && uvicorn app.main:app --port 7860"
start "Zuri_V frontend" cmd /k "cd frontend && npm run phone"
