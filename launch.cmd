@echo off
setlocal
set SCRIPT_DIR=%~dp0

where py >nul 2>nul
if %errorlevel%==0 (
  py -3 "%SCRIPT_DIR%launch.py" %*
  if errorlevel 1 pause
  exit /b %errorlevel%
)

where python >nul 2>nul
if %errorlevel%==0 (
  python "%SCRIPT_DIR%launch.py" %*
  if errorlevel 1 pause
  exit /b %errorlevel%
)

echo Python 3 was not found. Install Python and try again.
pause
exit /b 1
