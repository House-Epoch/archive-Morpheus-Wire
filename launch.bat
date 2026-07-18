@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>&1
title Story Atom
cd /d "%~dp0"

:ensure_venv
if not exist ".venv\Scripts\activate.bat" (
  echo [setup] Creating .venv ...
  where py >nul 2>&1
  if %ERRORLEVEL%==0 (
    py -3 -m venv .venv
  ) else (
    python -m venv .venv
  )
  if not exist ".venv\Scripts\activate.bat" (
    echo [error] Could not create .venv. Install Python 3 and retry.
    pause
    exit /b 1
  )
  call ".venv\Scripts\activate.bat"
  echo [setup] Installing requirements ...
  python -m pip install --upgrade pip
  python -m pip install -r requirements.txt
) else (
  call ".venv\Scripts\activate.bat"
)

if not exist ".env" (
  echo [warn] No .env found. Copy .env.example to .env and set XAI_API_KEY + DEEPSEEK_API.
  echo.
)

:menu
cls
echo.
echo  ========================================
echo   Story Atom - sandbox launcher
echo  ========================================
echo   Root: %CD%
echo   Venv: ACTIVE
echo.
if exist ".env" (echo   .env:  found) else (echo   .env:  MISSING)
echo.
echo   [1] Open shell only  (venv on, type commands yourself)
echo   [2] Start web UI     (python -m storyatom serve)
echo   [3] Run sample story (short_story.txt - uses API keys / costs tokens)
echo   [4] Package project  (graph + wiki, no LLM)
echo   [5] Usage / cost     (show usage.json for a project)
echo   [6] Run unit tests
echo   [7] List sandboxes
echo   [0] Exit
echo.
set "CHOICE="
set /p CHOICE="  Choose 0-7: "

if "%CHOICE%"=="1" goto shell
if "%CHOICE%"=="2" goto serve
if "%CHOICE%"=="3" goto run_sample
if "%CHOICE%"=="4" goto package
if "%CHOICE%"=="5" goto usage
if "%CHOICE%"=="6" goto tests
if "%CHOICE%"=="7" goto list_sb
if "%CHOICE%"=="0" goto end
echo   Invalid choice.
timeout /t 1 >nul
goto menu

:shell
echo.
echo  Venv active. Useful commands:
echo    python -m storyatom run samples\short_story.txt --name my-story
echo    python -m storyatom package --project PROJECT_ID
echo    python -m storyatom usage --project PROJECT_ID
echo    python -m storyatom serve
echo    python -m unittest discover -s tests -v
echo  Type exit to close this window.
echo.
cmd /k
goto end

:serve
echo.
echo  Starting server at http://localhost:8787
echo  Press Ctrl+C to stop, then any key for menu.
echo.
python -m storyatom serve
echo.
pause
goto menu

:run_sample
echo.
set "NAME=demo"
set /p NAME="  Project name [%NAME%]: "
if "%NAME%"=="" set "NAME=demo"
echo  Running pipeline for "%NAME%" (live API calls)...
python -m storyatom run samples\short_story.txt --name %NAME% --freedom balanced --scope short-film
echo.
pause
goto menu

:package
echo.
set "PID="
set /p PID="  Project id (folder name under sandboxes\): "
if "%PID%"=="" (
  echo  No id entered.
  pause
  goto menu
)
python -m storyatom package --project %PID%
echo.
pause
goto menu

:usage
echo.
set "PID="
set /p PID="  Project id (folder name under sandboxes\): "
if "%PID%"=="" (
  echo  No id entered.
  pause
  goto menu
)
python -m storyatom usage --project %PID% --recompute
echo.
pause
goto menu

:tests
echo.
python -m unittest discover -s tests -v
echo.
pause
goto menu

:list_sb
echo.
echo  sandboxes\
if exist "sandboxes" (
  dir /b /ad "sandboxes" 2>nul
  if errorlevel 1 echo  (empty)
) else (
  echo  (no sandboxes folder yet)
)
echo.
pause
goto menu

:end
endlocal
exit /b 0
