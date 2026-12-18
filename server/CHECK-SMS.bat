@echo off
cd /d "%~dp0"
echo.
echo Checking why the sign-in code is not arriving...
echo.
if not exist ".venv\Scripts\python.exe" (
  echo Run SETUP.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m app.tools.check_sms %1
echo.
pause
