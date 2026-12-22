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
rem 127.0.0.1: the tunnel connects from this PC, so nothing else on the Wi-Fi/LAN can reach plain http (N3-I23).
rem No WebSocket compression: messages are encrypted (incompressible) and it costs ~180 KB of memory per phone.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --log-level warning --ws-max-size 1048576 --ws-per-message-deflate false
echo.
echo The server stopped. If you see a red error above about the database,
echo check that PostgreSQL is running and the password in .env is right.
pause
