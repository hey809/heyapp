@echo off
cd /d "%~dp0"
echo.
echo Hey server - readiness check
echo Checking whether this server is safe to show a real user or a store reviewer...
echo.
if not exist ".venv\Scripts\python.exe" (
  echo Run SETUP.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m app.tools.ready
echo.
if errorlevel 1 (
  echo ^>^> Something above must be changed before real users. Fix it, then run this again.
) else (
  echo ^>^> Everything that must be true is true.
)
echo.
pause
