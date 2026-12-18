@echo off
rem Hey server - one-time setup. Install PostgreSQL first (see README.md).
cd /d "%~dp0"
title Hey server setup
echo.
echo === Hey server setup ===
echo.

rem --- Find a supported Python (3.12, 3.13 or 3.11). Newer preview versions (3.14+) can't install the packages. ---
set "PY="
for %%V in (3.12 3.13 3.11) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if defined PY goto havepy
set "PYVER="
for /f "tokens=2 delims= " %%A in ('python --version 2^>nul') do set "PYVER=%%A"
echo Python 3.12 was not found on this PC.
if defined PYVER echo (This PC has Python %PYVER%, which is too new for the server's packages.)
echo.
echo Install Python 3.12 from this page (scroll down, "Windows installer 64-bit"):
echo     https://www.python.org/downloads/release/python-31210/
echo In the installer tick "Add python.exe to PATH". Then run SETUP.bat again.
echo.
start "" "https://www.python.org/downloads/release/python-31210/"
pause
exit /b 1

:havepy
echo Using: %PY%

rem --- Rebuild the environment if it was made with a different Python ---
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>&1
  if errorlevel 1 (
    echo Removing the old environment ^(made with an unsupported Python^)...
    rmdir /s /q ".venv"
  )
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/4] Creating a Python environment for the server...
  %PY% -m venv .venv
  if errorlevel 1 goto failed
) else (
  echo [1/4] Python environment already exists.
)

echo [2/4] Installing server packages (a few minutes the first time: about 110 MB)... 
".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
".venv\Scripts\python.exe" -m pip install --quiet --only-binary=:all: -r requirements.txt
if errorlevel 1 goto failed

echo [3/4] Settings...
".venv\Scripts\python.exe" tools\make_env.py
if errorlevel 1 goto failed

echo [4/4] Downloading the Cloudflare tunnel (gives the server a public https address)...
if not exist "cloudflared.exe" (
  powershell -NoProfile -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing 'https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe' -OutFile 'cloudflared.exe'"
  if errorlevel 1 goto failed
) else (
  echo       already downloaded.
)

echo.
echo Setup finished. Double-click START-SERVER.bat to run the server.
pause
exit /b 0

:failed
echo.
echo Setup stopped because of the error above. Send a screenshot of this window.
pause
exit /b 1
