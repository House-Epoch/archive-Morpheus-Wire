@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul 2>&1
title Story Atom v1.5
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
    echo [error] Could not create .venv. Install Python 3.11+ and retry.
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

:: Existing venvs only install on create. Catch missing intake/package deps
:: without reinstalling the world every launch.
python -c "import docx, pypdf, reportlab, httpx, dotenv" 1>nul 2>nul
if errorlevel 1 (
  echo [setup] Missing packages — installing requirements.txt ...
  python -m pip install -r requirements.txt
  if errorlevel 1 (
    echo [error] pip install failed. Run: python -m pip install -r requirements.txt
    pause
    exit /b 1
  )
)

if not exist ".env" (
  echo [warn] No .env found. Copy .env.example to .env and set XAI_API_KEY + DEEPSEEK_API.
  echo.
)

:first_screen
cls
echo.
echo  ==========================================================
echo   Story Atom v1.5 - local ops
echo  ==========================================================
echo   Root: %CD%
if exist ".env" (echo   .env: found) else (echo   .env: MISSING - live runs will fail)
echo.
echo   PRODUCT RUN                         live API calls, costs money
echo     [1] Production   source -^> scope -^> freedom -^> budget -^> wiki.pdf
echo     [2] Test         same + each wave's raw agent output under wave_logs\
echo.
echo   TOOLS
echo     [3] Advanced menu    tests, intake-only, package, gates, status...
echo     [0] Shell with the venv active
echo     [q] Quit
echo.
set "CHOICE="
set /p CHOICE="  Choose: "

if "%CHOICE%"=="1"  goto production
if "%CHOICE%"=="2"  goto test_run
if "%CHOICE%"=="3"  goto advanced
if "%CHOICE%"=="0"  goto shell
if /i "%CHOICE%"=="q" goto end
echo   Invalid choice.
timeout /t 1 >nul
goto first_screen

:: ---------------------------------------------------------------- product

:production
echo.
echo  Production run — wiki PDF is the primary deliverable.
echo  You will be asked: source path, scope, freedom, frame budget.
echo.
python -m storyatom start --mode production
echo.
pause
goto first_screen

:test_run
echo.
echo  Test run — same package as production, plus wave_logs\ for every
echo  call's raw *.output.json (LIVE.md updates after each wave).
echo.
python -m storyatom start --mode test
echo.
pause
goto first_screen

:: ---------------------------------------------------------------- advanced

:advanced
cls
echo.
echo  ==========================================================
echo   Advanced tools
echo  ==========================================================
echo.
echo   TESTS ^& CHECKS                     no API keys, no cost
echo     [1] Run all tests
echo     [2] Run all tests - verbose
echo     [3] Run one test file
echo     [4] Check config, keys and model tiers
echo     [5] Read what the agents wrote    first thing after a live run
echo.
echo   PIPELINE                            scripted steps
echo     [6] Intake a source only     wave 0, no LLM
echo     [7] Show project status
echo     [8] Run waves                LIVE - costs money
echo     [9] Package - graph, map, wiki PDF, report
echo    [10] Render the document map only
echo    [11] Usage / cost
echo    [12] Open a gate
echo    [13] List sandboxes
echo.
echo     [b] Back to first screen
echo     [q] Quit
echo.
set "ACH="
set /p ACH="  Choose: "

if "%ACH%"=="1"  goto tests
if "%ACH%"=="2"  goto tests_v
if "%ACH%"=="3"  goto tests_one
if "%ACH%"=="4"  goto doctor
if "%ACH%"=="5"  goto check
if "%ACH%"=="6"  goto intake
if "%ACH%"=="7"  goto status
if "%ACH%"=="8"  goto run_waves
if "%ACH%"=="9"  goto package
if "%ACH%"=="10" goto map
if "%ACH%"=="11" goto usage
if "%ACH%"=="12" goto gate
if "%ACH%"=="13" goto list_sb
if /i "%ACH%"=="b" goto first_screen
if /i "%ACH%"=="q" goto end
echo   Invalid choice.
timeout /t 1 >nul
goto advanced

:: ---------------------------------------------------------------- tests

:tests
echo.
echo  Running the full suite ...
echo.
python -m pytest tests -q
echo.
pause
goto advanced

:tests_v
echo.
python -m pytest tests -v
echo.
pause
goto advanced

:tests_one
echo.
echo  Test files:
for %%f in (tests\test_*.py) do echo    %%~nf
echo.
set "TF="
set /p TF="  Module name (e.g. test_canon), blank to cancel: "
if "%TF%"=="" goto advanced
echo.
python -m pytest tests\%TF%.py -v
echo.
pause
goto advanced

:doctor
echo.
python scripts\doctor.py
echo.
pause
goto advanced

:check
call :ask_pid
if "%PID%"=="" goto advanced
echo.
echo   [1] The whole record   [2] One agent   [3] One wave   [4] Against the last one   [5] History
set "CM=1"
set /p CM="  Which [%CM%]: "
echo.
if "%CM%"=="2" (
  set "AG="
  set /p AG="  Agent name, e.g. frame_agent: "
  python -m storyatom check --project %PID% --agent "!AG!"
) else if "%CM%"=="3" (
  set "WV="
  set /p WV="  Wave, e.g. 3: "
  python -m storyatom check --project %PID% --wave "!WV!"
) else if "%CM%"=="4" (
  python -m storyatom check --project %PID% --compare
) else if "%CM%"=="5" (
  python -m storyatom check --project %PID% --history
) else (
  python -m storyatom check --project %PID%
)
echo.
pause
goto advanced

:: ---------------------------------------------------------------- pipeline

:intake
echo.
set "SRC="
set /p SRC="  Source file (drag it here, or a path): "
if "%SRC%"=="" goto advanced
set "SRC=%SRC:"=%"
set "NAME="
set /p NAME="  Project name: "
if "%NAME%"=="" set "NAME=untitled"
set "SC=short-film"
set /p SC="  Scope [%SC%]: "
set "FR=balanced"
set /p FR="  Freedom [%FR%]: "
set "FB=40"
set /p FB="  Frame budget integer, 0=none [%FB%]: "
echo.
python -m storyatom intake "%SRC%" --name "%NAME%" --scope %SC% --freedom %FR% --frame-budget %FB%
echo.
pause
goto advanced

:status
call :ask_pid
if "%PID%"=="" goto advanced
echo.
python -m storyatom status --project %PID%
echo.
pause
goto advanced

:run_waves
call :ask_pid
if "%PID%"=="" goto advanced
echo.
echo   Waves: 1 2 2.5 3 3.2 3.5 4 5 6 7 8
echo   Blank runs every wave. Use gate 'none' for a full unattended cut.
set "WV="
set /p WV="  Waves to run [all]: "
set "FR=balanced"
set /p FR="  Freedom - strict, balanced, creative [%FR%]: "
set "SC=short-film"
set /p SC="  Scope - full-feature, feature-length, short-film, comic, trailer [%SC%]: "
set "FB="
set /p FB="  Frame budget integer, blank = project default: "
set "GT=none"
set /p GT="  Gate after wave, or 'none' [%GT%]: "
echo.
echo   *** This makes live API calls and costs money. ***
set "OK="
set /p OK="  Type y to run: "
if /i not "%OK%"=="y" goto advanced
echo.
set "FB_ARG="
if not "%FB%"=="" set "FB_ARG=--frame-budget %FB%"
if "%WV%"=="" (
  python -m storyatom run --project %PID% --freedom %FR% --scope %SC% --gate %GT% %FB_ARG% --verbose
) else (
  python -m storyatom run --project %PID% --waves %WV% --freedom %FR% --scope %SC% --gate %GT% %FB_ARG% --verbose
)
echo.
pause
goto advanced

:package
call :ask_pid
if "%PID%"=="" goto advanced
echo.
python -m storyatom package --project %PID%
echo.
echo  Wiki PDF : sandboxes\%PID%\wiki\project_wiki.pdf
echo  Graph    : sandboxes\%PID%\graph\project_graph.json
echo  Map      : sandboxes\%PID%\map\
echo  Report   : sandboxes\%PID%\REPORT.md
echo.
set "OPEN="
set /p OPEN="  Open the wiki PDF now? [y/N]: "
if /i "%OPEN%"=="y" start "" "sandboxes\%PID%\wiki\project_wiki.pdf"
goto advanced

:map
call :ask_pid
if "%PID%"=="" goto advanced
echo.
python -m storyatom map --project %PID%
echo.
echo  Document map: sandboxes\%PID%\map\
echo.
set "OPEN="
set /p OPEN="  Open the folder? [y/N]: "
if /i "%OPEN%"=="y" start "" "sandboxes\%PID%\map"
goto advanced

:usage
call :ask_pid
if "%PID%"=="" goto advanced
echo.
echo   [1] Full invoice   [2] Per wave and per agent only
set "UM=1"
set /p UM="  Which [%UM%]: "
echo.
if "%UM%"=="2" (
  python -m storyatom usage --project %PID% --by-wave
) else (
  python -m storyatom usage --project %PID%
)
echo.
pause
goto advanced

:gate
call :ask_pid
if "%PID%"=="" goto advanced
set "WV=3.5"
set /p WV="  Gated wave [%WV%]: "
echo.
python -m storyatom gate --project %PID% --wave %WV%
echo.
set "REL="
set /p REL="  Release this gate so the next run continues? [y/N]: "
if /i "%REL%"=="y" python -m storyatom gate --project %PID% --wave %WV% --resume
echo.
pause
goto advanced

:list_sb
echo.
echo  sandboxes\
if exist "sandboxes" (
  dir /b /ad "sandboxes" 2>nul
  if errorlevel 1 echo   (empty)
) else (
  echo   (no sandboxes folder yet)
)
echo.
pause
goto advanced

:shell
echo.
echo  Venv active. Product ops:
echo.
echo    python -m storyatom
echo    python -m storyatom start --mode production
echo    python -m storyatom start --mode test
echo    python -m storyatom start --mode test --source samples\short_story.txt --scope short-film --freedom balanced --frame-budget 40 --yes
echo.
echo  Scripted:
echo    python -m storyatom intake SOURCE --name NAME --scope short-film --freedom balanced --frame-budget 40
echo    python -m storyatom run --project ID --gate none --verbose
echo    python -m storyatom package --project ID
echo.
echo  Type exit to close this window.
echo.
cmd /k
goto end

:: ---------------------------------------------------------------- helpers

:ask_pid
set "PID="
echo.
if exist "sandboxes" (
  echo  Projects:
  for /d %%d in (sandboxes\*) do echo    %%~nxd
  echo.
)
set /p PID="  Project id (blank to cancel): "
exit /b 0

:end
endlocal
exit /b 0