@echo off
rem Hey server - starts the API and a public https address (Cloudflare tunnel).
cd /d "%~dp0"
title Hey server
if not exist ".venv\Scripts\python.exe" (
  echo Run SETUP.bat first.
  pause
  exit /b 1
)

rem Public address in its own window
start "Hey - public address" ".venv\Scripts\python.exe" tools\tunnel.py

echo.
echo Hey server is starting on this laptop. Keep this window open.
echo The public address appears in the other window ("Hey - public address").
echo Press Ctrl+C here to stop the server.
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --log-level warning --ws-max-size 1048576
echo.
echo The server stopped. If you see a red error above about the database,
echo check that PostgreSQL is running and the password in .env is right.
pause
