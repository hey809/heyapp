@echo off
rem Hey server - deletes the WHOLE database and all stored files (fresh start for 6.0). No undo.
cd /d "%~dp0"
title Hey server - RESET DATABASE
if not exist ".venv\Scripts\python.exe" (
  echo Run SETUP.bat first.
  pause
  exit /b 1
)
echo.
echo === RESET THE HEY DATABASE ===
echo.
echo This deletes EVERYTHING on this server:
echo   - every account, profile, connection, group, chat and call log
echo   - every uploaded file, profile photo and verification record
echo Your settings file (.env) is kept. There is NO undo and NO backup is made.
echo.
echo FIRST close the Hey server window if it is running (click it, press Ctrl+C).
echo This script does not stop it for you.
echo.
echo Afterwards everyone must sign out and sign in again, or uninstall and
echo reinstall the Hey app: their accounts will no longer exist.
echo.
set "ANSWER="
set /p "ANSWER=To continue type DELETE EVERYTHING (capital letters) and press Enter: "
if not "%ANSWER%"=="DELETE EVERYTHING" (
  echo.
  echo Nothing was deleted.
  pause
  exit /b 1
)
echo.
".venv\Scripts\python.exe" -m app.tools.reset_db --yes-delete-everything
if errorlevel 1 (
  echo.
  echo The reset did NOT finish. Read the message above. If it says the server is
  echo still running, close the server window and run this again.
  pause
  exit /b 1
)
echo.
echo The database is empty. Double-click START-SERVER.bat to run the server.
pause
exit /b 0
