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

if not exist ".env" (
  echo [warn] No .env found. Copy .env.example to .env and set XAI_API_KEY + DEEPSEEK_API.
  echo.
)

:menu
cls
echo.
echo  ==========================================================
echo   Story Atom v1.5 - the wave pipeline
echo  ==========================================================
echo   Root: %CD%
if exist ".env" (echo   .env: found) else (echo   .env: MISSING - live runs will fail)
echo.
echo   TESTS ^& CHECKS                     no API keys, no cost
echo     [1] Run all tests
echo     [2] Run all tests - verbose
echo     [3] Run one test file
echo     [4] Check config, keys and model tiers
echo     [5] Read what the agents wrote    first thing after a live run
echo.
echo   PIPELINE                            [8] and [9] cost tokens
echo     [6] Intake a source          wave 0, no LLM
echo     [7] Show project status
echo     [8] Run waves                LIVE - costs money
echo     [9] Run the sample story     LIVE - costs money
echo.
echo   READ THE GRAPH                      no LLM, no cost
echo    [10] Package - graph, map, wiki PDF, report
echo    [11] Render the document map only
echo    [12] Usage / cost - per wave and per agent
echo    [13] Open a gate and read its report
echo    [14] List sandboxes
echo.
echo     [0] Shell with the venv active
echo     [q] Quit
echo.
set "CHOICE="
set /p CHOICE="  Choose: "

if "%CHOICE%"=="1"  goto tests
if "%CHOICE%"=="2"  goto tests_v
if "%CHOICE%"=="3"  goto tests_one
if "%CHOICE%"=="4"  goto doctor
if "%CHOICE%"=="5"  goto check
if "%CHOICE%"=="6"  goto intake
if "%CHOICE%"=="7"  goto status
if "%CHOICE%"=="8"  goto run_waves
if "%CHOICE%"=="9"  goto run_sample
if "%CHOICE%"=="10" goto package
if "%CHOICE%"=="11" goto map
if "%CHOICE%"=="12" goto usage
if "%CHOICE%"=="13" goto gate
if "%CHOICE%"=="14" goto list_sb
if "%CHOICE%"=="0"  goto shell
if /i "%CHOICE%"=="q" goto end
echo   Invalid choice.
timeout /t 1 >nul
goto menu

:: ---------------------------------------------------------------- tests

:tests
echo.
echo  Running the full suite ...
echo.
python -m unittest discover -s tests
echo.
pause
goto menu

:tests_v
echo.
python -m unittest discover -s tests -v
echo.
pause
goto menu

:tests_one
echo.
echo  Test files:
for %%f in (tests\test_*.py) do echo    %%~nf
echo.
set "TF="
set /p TF="  Module name (e.g. test_canon), blank to cancel: "
if "%TF%"=="" goto menu
echo.
python -m unittest tests.%TF% -v
echo.
pause
goto menu

:doctor
echo.
python scripts\doctor.py
echo.
pause
goto menu

:: Replay over the artifacts a run left on disk. No keys, no calls, no cost, and
:: it never fails - so it is the first thing to run after a live run, and it can
:: be re-run as often as a role prompt is edited.
:check
call :ask_pid
if "%PID%"=="" goto menu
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
goto menu

:: ---------------------------------------------------------------- pipeline

:intake
echo.
set "SRC="
set /p SRC="  Source file (drag it here, or a path): "
if "%SRC%"=="" goto menu
set "SRC=%SRC:"=%"
set "NAME="
set /p NAME="  Project name: "
if "%NAME%"=="" set "NAME=untitled"
echo.
python -m storyatom intake "%SRC%" --name "%NAME%"
echo.
pause
goto menu

:status
call :ask_pid
if "%PID%"=="" goto menu
echo.
python -m storyatom status --project %PID%
echo.
pause
goto menu

:run_waves
call :ask_pid
if "%PID%"=="" goto menu
echo.
echo   Waves: 1 2 2.5 3 3.2 3.5 4 5 6 7 8
echo   Blank runs every wave. A gated wave stops and waits for you.
set "WV="
set /p WV="  Waves to run [all]: "
set "FR=balanced"
set /p FR="  Freedom - strict, balanced, creative [%FR%]: "
set "SC=feature-length"
set /p SC="  Scope - full-feature, feature-length, short-film, comic, trailer [%SC%]: "
set "GT=3.5"
set /p GT="  Gate after wave, or 'none' [%GT%]: "
echo.
echo   *** This makes live API calls and costs money. ***
set "OK="
set /p OK="  Type y to run: "
if /i not "%OK%"=="y" goto menu
echo.
if "%WV%"=="" (
  python -m storyatom run --project %PID% --freedom %FR% --scope %SC% --gate %GT%
) else (
  python -m storyatom run --project %PID% --waves %WV% --freedom %FR% --scope %SC% --gate %GT%
)
echo.
pause
goto menu

:run_sample
echo.
set "NAME=demo"
set /p NAME="  Project name [%NAME%]: "
if "%NAME%"=="" set "NAME=demo"
echo.
echo   *** This makes live API calls and costs money. ***
set "OK="
set /p OK="  Type y to run: "
if /i not "%OK%"=="y" goto menu
echo.
python -m storyatom intake samples\short_story.txt --name %NAME%
echo.
echo  Now run the waves with [7], using the project id printed above.
echo.
pause
goto menu

:: ---------------------------------------------------------------- reading

:package
call :ask_pid
if "%PID%"=="" goto menu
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
goto menu

:map
call :ask_pid
if "%PID%"=="" goto menu
echo.
python -m storyatom map --project %PID%
echo.
echo  Document map: sandboxes\%PID%\map\
echo.
set "OPEN="
set /p OPEN="  Open the folder? [y/N]: "
if /i "%OPEN%"=="y" start "" "sandboxes\%PID%\map"
goto menu

:usage
call :ask_pid
if "%PID%"=="" goto menu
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
goto menu

:gate
call :ask_pid
if "%PID%"=="" goto menu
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
goto menu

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
goto menu

:shell
echo.
echo  Venv active. The commands this menu runs:
echo.
echo    python -m unittest discover -s tests
echo    python -m storyatom intake SOURCE --name NAME
echo    python -m storyatom run --project ID --waves 1 2 2.5 --scope comic --gate none
echo    python -m storyatom check --project ID [--agent NAME] [--wave W] [--compare]
echo    python -m storyatom gate --project ID --wave 3.5 [--resume]
echo    python -m storyatom ask --project ID "Ren should read older"
echo    python -m storyatom apply --project ID --patchset ask_0001
echo    python -m storyatom map --project ID
echo    python -m storyatom package --project ID
echo    python -m storyatom usage --project ID --by-wave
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
