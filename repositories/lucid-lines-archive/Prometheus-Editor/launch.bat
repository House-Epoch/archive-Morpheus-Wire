@echo off
setlocal enabledelayedexpansion

:: PROMETHEUS DIRECTOR - Launcher
::
:: This batch file provides a choice between:
:: 1. GUI Mode (CustomTkinter graphical interface) - DEFAULT
:: 2. Terminal Mode (text-based interface)

:: Configure Python executable. If PYTHON is already defined in the
:: environment, we respect it. Otherwise, fall back to the original
:: hard-coded path (you can edit this to match your system).
if not defined PYTHON (
    set "PYTHON=C:\Users\Nikoles\AppData\Local\Programs\Python\Python314\python.exe"
)

set "SCRIPTS=%~dp0scripts"

echo.
echo ============================================================
echo   PROMETHEUS DIRECTOR
echo ============================================================
echo.
echo   [1] Launch GUI (Graphical Interface) - RECOMMENDED
echo   [2] Launch Terminal UI (Text-based)
echo.
echo ============================================================
echo.

set /p mode_choice="Select mode [1]: "
if "%mode_choice%"=="" set mode_choice=1

if "%mode_choice%"=="1" (
    echo.
    echo Starting Prometheus Director GUI...
    echo.
    "%PYTHON%" "%SCRIPTS%\gui\main.py"
    set "EXITCODE=%ERRORLEVEL%"
) else if "%mode_choice%"=="2" (
    echo.
    echo Starting Prometheus Terminal UI...
    echo.
    "%PYTHON%" "%SCRIPTS%\prometheus_ui.py"
    set "EXITCODE=%ERRORLEVEL%"
) else (
    echo Invalid choice. Starting GUI by default...
    "%PYTHON%" "%SCRIPTS%\gui\main.py"
    set "EXITCODE=%ERRORLEVEL%"
)

echo.
echo Prometheus Director exited with code %EXITCODE%.
echo Press any key to close this window...
pause >nul

endlocal & exit /b %EXITCODE%

:: ============================================================
:: EXISTING PROJECT SELECTION
:: ============================================================
:existing_project
cls
echo.
echo ============================================================
echo   SELECT PROJECT
echo ============================================================
echo.
echo   --- SINGLE PROJECTS ---
echo.

:: Count and list single projects
set project_count=0
for /d %%D in ("%PROJECTS_DIR%\*") do (
    set /a project_count+=1
    set "project_!project_count!=%%~nxD"
    set "project_type_!project_count!=single"
    echo   [!project_count!] [Single] %%~nxD
)

set single_count=%project_count%

echo.
echo   --- SERIES ---
echo.

:: Count and list series
for /d %%D in ("%SERIES_DIR%\*") do (
    set /a project_count+=1
    set "project_!project_count!=%%~nxD"
    set "project_type_!project_count!=series"
    echo   [!project_count!] [Series] %%~nxD
)

if %project_count%==0 (
    echo.
    echo   No projects or series found.
    echo   Create one using option [1].
    echo.
    pause
    goto menu
)

echo.
echo   [B] Back to main menu
echo.
echo ============================================================
echo.

set /p project_choice="Select: "

if /i "%project_choice%"=="b" goto menu
if /i "%project_choice%"=="B" goto menu

:: Validate numeric input
set "valid="
for /L %%i in (1,1,%project_count%) do (
    if "%project_choice%"=="%%i" set "valid=1"
)

if not defined valid (
    echo Invalid choice. Press any key to try again...
    pause >nul
    goto existing_project
)

:: Get selected project/series
set "selected_project=!project_%project_choice%!"
set "project_type=!project_type_%project_choice%!"

if "%project_type%"=="series" (
    set "selected_series=%selected_project%"
    goto series_menu
)

goto project_menu

:: ============================================================
:: SERIES MENU - Select child project
:: ============================================================
:series_menu
cls
echo.
echo ============================================================
echo   SERIES: %selected_series%
echo ============================================================
echo.

:: List child projects
set child_count=0
for /d %%D in ("%SERIES_DIR%\%selected_series%\projects\*") do (
    set /a child_count+=1
    set "child_!child_count!=%%~nxD"
    echo   [!child_count!] %%~nxD
)

if %child_count%==0 (
    echo   No projects in this series yet.
)

echo.
set /a new_child_opt=%child_count%+1
echo   [%new_child_opt%] Create New Project in Series
echo.
echo   [B] Back
echo.
echo ============================================================
echo.

set /p child_choice="Select: "

if /i "%child_choice%"=="b" goto existing_project
if /i "%child_choice%"=="B" goto existing_project

if "%child_choice%"=="%new_child_opt%" goto create_child_project

:: Validate
set "valid="
for /L %%i in (1,1,%child_count%) do (
    if "%child_choice%"=="%%i" set "valid=1"
)

if not defined valid (
    echo Invalid choice. Press any key to try again...
    pause >nul
    goto series_menu
)

set "selected_project=!child_%child_choice%!"
set "project_type=series_child"
goto project_menu

:create_child_project
cls
echo.
echo ============================================================
echo   CREATE PROJECT IN SERIES: %selected_series%
echo ============================================================
echo.
set /p child_name="Enter project name (use underscores): "

if "%child_name%"=="" (
    echo Project name required.
    pause
    goto series_menu
)

set "NEW_CHILD=%SERIES_DIR%\%selected_series%\projects\%child_name%"
if exist "%NEW_CHILD%" (
    echo Project already exists!
    pause
    goto series_menu
)

mkdir "%NEW_CHILD%\script"
mkdir "%NEW_CHILD%\moodboard"
mkdir "%NEW_CHILD%\character_variations"
mkdir "%NEW_CHILD%\output"
mkdir "%NEW_CHILD%\config"

echo.
echo Project created: %child_name%
echo.
set "selected_project=%child_name%"
set "project_type=series_child"
pause
goto project_menu

:: ============================================================
:: PROJECT MENU
:: ============================================================
:project_menu
cls
echo.
echo ============================================================
echo   PROJECT: %selected_project%
if "%project_type%"=="series_child" echo   SERIES: %selected_series%
echo ============================================================
echo.
echo   --- SCRIPT DEVELOPMENT ---
echo   [1] Give Pitch (Initial Input)
echo   [2] Open Script (STORY_DOCUMENT.md)
echo   [3] Prometheus Writer (Full 4-Step Pipeline)
echo   [4] Script Ingestion (External Script to Prompts)
echo.
echo   --- STORYBOARD ---
echo   [5] GENERATE (Full Storyboard + Quality Check)
echo   [6] EDIT (Modify Story/Characters)
echo.
echo   --- UTILITIES ---
echo   [7] Extract Characters (+ Labeler)
echo   [8] Moodboard Mosaic
echo.
echo   [B] Back
echo.
echo ============================================================
echo.

set /p pm_choice="Select: "

if /i "%pm_choice%"=="b" goto existing_project
if /i "%pm_choice%"=="B" goto existing_project
if "%pm_choice%"=="1" goto pitch_editor
if "%pm_choice%"=="2" goto open_script
if "%pm_choice%"=="3" goto prometheus_writer
if "%pm_choice%"=="4" goto ingest_script
if "%pm_choice%"=="5" goto storyboard_generate
if "%pm_choice%"=="6" goto storyboard_edit
if "%pm_choice%"=="7" goto extract_characters
if "%pm_choice%"=="8" goto moodboard_mosaic

echo Invalid choice. Press any key to try again...
pause >nul
goto project_menu

:: ============================================================
:: GIVE PITCH
:: ============================================================
:pitch_editor
cls
echo.
echo ============================================================
echo   GIVE PITCH - %selected_project%
echo ============================================================
echo.

if "%project_type%"=="series_child" (
    set "PITCH_PATH=%SERIES_DIR%\%selected_series%\projects\%selected_project%\script\pitch.md"
) else (
    set "PITCH_PATH=%PROJECTS_DIR%\%selected_project%\inputs\script\pitch.md"
)

:: Create pitch file if it doesn't exist
if not exist "%PITCH_PATH%" (
    echo No pitch file found. Creating new pitch template...

    :: Ensure directory exists
    for %%F in ("%PITCH_PATH%") do (
        if not exist "%%~dpF" mkdir "%%~dpF"
    )

    :: Create pitch template
    (
        echo # %selected_project% - Pitch
        echo.
        echo ## What is this file?
        echo.
        echo This is your pitch - the starting idea or concept for your project.
        echo Just type your story idea below, save the file, and close it.
        echo.
        echo ## How to use
        echo.
        echo 1. Delete these instructions
        echo 2. Write your story idea in your own words
        echo 3. Save the file ^(Ctrl+S^) and close it
        echo 4. Go back to the menu and run Prometheus Writer
        echo.
        echo ## Tips
        echo.
        echo Feel free to write whatever you feel is needed to tell your story.
        echo There is no specific format - just describe your idea in your own way.
        echo.
        echo If you have details about characters, settings, or scenes, include them!
        echo If not, no worries - Prometheus will help develop the rest.
        echo.
        echo ---
        echo.
        echo [Write your story idea here...]
        echo.
    ) > "%PITCH_PATH%"

    echo.
    echo Created pitch.md with template
    echo.
)

echo Current pitch:
echo ----------------------------------------
type "%PITCH_PATH%"
echo.
echo ----------------------------------------

echo.
echo   [1] Edit in Notepad
echo   [2] View Full Pitch
echo   [B] Back
echo.

set /p pitch_choice="Select: "

if /i "%pitch_choice%"=="b" goto project_menu
if /i "%pitch_choice%"=="B" goto project_menu
if "%pitch_choice%"=="1" (
    notepad "%PITCH_PATH%"
    goto project_menu
)
if "%pitch_choice%"=="2" (
    type "%PITCH_PATH%"
    pause
    goto pitch_editor
)

goto pitch_editor

:: ============================================================
:: OPEN SCRIPT (STORY_DOCUMENT.md)
:: ============================================================
:open_script
cls
echo.
echo ============================================================
echo   OPEN SCRIPT - %selected_project%
echo ============================================================
echo.

if "%project_type%"=="series_child" (
    set "SCRIPT_PATH=%SERIES_DIR%\%selected_series%\projects\%selected_project%\script\STORY_DOCUMENT.md"
) else (
    set "SCRIPT_PATH=%PROJECTS_DIR%\%selected_project%\inputs\script\STORY_DOCUMENT.md"
)

:: Create script file if it doesn't exist
if not exist "%SCRIPT_PATH%" (
    echo No script file found. Creating new STORY_DOCUMENT.md...

    :: Ensure directory exists
    for %%F in ("%SCRIPT_PATH%") do (
        if not exist "%%~dpF" mkdir "%%~dpF"
    )

    :: Create script template
    (
        echo # %selected_project% - Story Document
        echo.
        echo ---
        echo ## HOW TO POPULATE THIS DOCUMENT
        echo.
        echo **Option A: Paste Your Script**
        echo If you already have a script, delete this instructions section and paste your script below.
        echo.
        echo **Option B: Generate with Prometheus Writer**
        echo 1. Go back to menu and select [1] Give Pitch
        echo 2. Write your story pitch ^(logline, synopsis, characters, setting^)
        echo 3. Select [3] Prometheus Writer to have Claude 4.5 develop your pitch into a full script
        echo 4. Prometheus will automatically populate this document
        echo.
        echo ---
        echo.
        echo ## Overview
        echo [Story overview and premise]
        echo.
        echo ## Characters
        echo.
        echo ### [CHARACTER_NAME]
        echo - **Description**: [Physical appearance, personality]
        echo - **Role**: [Their role in the story]
        echo - **Tag**: [CHARACTER_TAG]
        echo.
        echo ## Story
        echo.
        echo ### Act 1
        echo [Opening scenes and setup]
        echo.
        echo ### Act 2
        echo [Rising action and conflict]
        echo.
        echo ### Act 3
        echo [Climax and resolution]
    ) > "%SCRIPT_PATH%"

    echo.
    echo Created STORY_DOCUMENT.md with template
    echo.
)

echo Opening STORY_DOCUMENT.md in default editor...
start "" "%SCRIPT_PATH%"
echo.
echo Press any key to return to menu...
pause >nul
goto project_menu

:: ============================================================
:: PROMETHEUS WRITER (Script Agent)
:: ============================================================
:prometheus_writer
cls
echo.
echo ============================================================
echo   PROMETHEUS WRITER - %selected_project%
echo ============================================================
echo.
echo   3-Step Pipeline powered by Gemini:
echo.
echo   Step 1: pitch.md -^> STORY_DOCUMENT.md (Full narrative)
echo   Step 2: STORY_DOCUMENT.md -^> Beat_Up.md (Shot outline)
echo   Step 3: STORY + Beat_Up -^> Storyboard_Prompts.txt (Detailed prompts)
echo.
echo   [1] Run Full Pipeline (All 3 Steps)
echo   [2] Step 1 Only (Story from Pitch)
echo   [3] Step 2 Only (Shot Outline from Story)
echo   [4] Step 3 Only (Prompts from Story + Outline)
echo   [B] Back
echo.

set /p pw_choice="Select: "

if /i "%pw_choice%"=="b" goto project_menu
if /i "%pw_choice%"=="B" goto project_menu

if "%pw_choice%"=="1" (
    echo.
    echo ============================================================
    echo   STEP 1/3: Story Development
    echo ============================================================
    "%PYTHON%" "%SCRIPTS%\prometheus_writer.py" "%selected_project%" --api gemini
    if errorlevel 1 goto pw_error
    echo.
    echo ============================================================
    echo   STEP 2/3: Beat Writer (Shot Outline)
    echo ============================================================
    "%PYTHON%" "%SCRIPTS%\beat_writer.py" "%selected_project%" --api gemini
    if errorlevel 1 goto pw_error
    echo.
    echo ============================================================
    echo   STEP 3/3: Prompt Configurator
    echo ============================================================
    "%PYTHON%" "%SCRIPTS%\prompt_configurator.py" "%selected_project%" --api gemini
    if errorlevel 1 goto pw_error
    echo.
    echo ============================================================
    echo   PIPELINE COMPLETE
    echo ============================================================
    pause
    goto project_menu
)

if "%pw_choice%"=="2" (
    echo.
    echo Running Step 1: Story Development...
    "%PYTHON%" "%SCRIPTS%\prometheus_writer.py" "%selected_project%" --api gemini
    pause
    goto project_menu
)

if "%pw_choice%"=="3" (
    echo.
    echo Running Step 2: Beat Writer (Shot Outline)...
    "%PYTHON%" "%SCRIPTS%\beat_writer.py" "%selected_project%" --api gemini
    pause
    goto project_menu
)

if "%pw_choice%"=="4" (
    echo.
    echo Running Step 3: Prompt Configurator...
    "%PYTHON%" "%SCRIPTS%\prompt_configurator.py" "%selected_project%" --api gemini
    pause
    goto project_menu
)

goto prometheus_writer

:pw_error
echo.
echo   [!] Pipeline step failed. Check output above.
pause
goto project_menu

:: ============================================================
:: SCRIPT INGESTION (External Script -> Prompts)
:: ============================================================
:ingest_script
cls
echo.
echo ============================================================
echo   SCRIPT INGESTION - %selected_project%
echo ============================================================
echo.

:: Set paths for checking
if "%project_type%"=="series_child" (
    set "SCRIPT_DIR=%SERIES_DIR%\%selected_series%\projects\%selected_project%\script"
    set "CONFIG_DIR=%SERIES_DIR%\%selected_series%\projects\%selected_project%\config"
) else (
    set "SCRIPT_DIR=%PROJECTS_DIR%\%selected_project%\inputs\script"
    set "CONFIG_DIR=%PROJECTS_DIR%\%selected_project%\config"
)

set "STORY_DOC=%SCRIPT_DIR%\STORY_DOCUMENT.md"
set "BEAT_UP=%SCRIPT_DIR%\Beat_Up.md"
set "SHOT_LIST=%SCRIPT_DIR%\SHOT_LIST.md"
set "STORYBOARD_PROMPTS=%SCRIPT_DIR%\Storyboard_Prompts.txt"
set "LAST_INGEST=%CONFIG_DIR%\.last_ingest"

:: Check ingestion status
set "needs_ingest=0"
set "ingest_reason="

:: Check if STORY_DOCUMENT.md exists
if not exist "%STORY_DOC%" (
    echo   [!] No STORY_DOCUMENT.md found - nothing to ingest
    echo.
    echo   Paste your external script in Open Script first.
    echo.
    pause
    goto project_menu
)

:: Check if Storyboard_Prompts.txt exists (never ingested)
if not exist "%STORYBOARD_PROMPTS%" (
    set "needs_ingest=1"
    set "ingest_reason=No Storyboard_Prompts.txt found - initial ingestion needed"
    goto :show_ingest_status
)

:: Check if .last_ingest marker exists
if not exist "%LAST_INGEST%" (
    set "needs_ingest=1"
    set "ingest_reason=No ingestion record found - ingestion recommended"
    goto :show_ingest_status
)

:: Compare file timestamps
for %%A in ("%STORY_DOC%") do set "story_date=%%~tA"
for %%A in ("%LAST_INGEST%") do set "ingest_date=%%~tA"

if "%story_date%" GTR "%ingest_date%" (
    set "needs_ingest=1"
    set "ingest_reason=STORY_DOCUMENT.md modified since last ingestion"
)

:show_ingest_status
echo   Script Ingestion processes external scripts into storyboard prompts.
echo.
echo   --- MODES ---
echo   [1] PROMETHEUS WRITER (Recommended)
echo       Truly agentic system with quality gates and iteration.
echo       - Dynamic task planning based on complexity
echo       - Self-evaluation after each phase (75+ to pass)
echo       - Automatic revision if quality not met
echo       - Develops characters, environments, sequences
echo.
echo   [2] LEGACY INGESTION (Steps 2-3 only)
echo       Direct conversion: STORY_DOCUMENT -^> Beat_Up -^> Prompts
echo.

if "%needs_ingest%"=="1" (
    echo   ============================================
    echo   [!] INGESTION NEEDED
    echo   --------------------------------------------
    echo   %ingest_reason%
    echo   ============================================
) else (
    echo   ============================================
    echo   [OK] INGESTION UP TO DATE
    echo   --------------------------------------------
    echo   Last ingested: %ingest_date%
    echo   ============================================
)
echo.
echo   [B] Back
echo.

set /p ing_choice="Select: "

if /i "%ing_choice%"=="b" goto project_menu
if /i "%ing_choice%"=="B" goto project_menu

if "%ing_choice%"=="1" (
    echo.
    echo ============================================================
    echo   PROMETHEUS WRITER - Truly Agentic Story Development
    echo ============================================================
    echo.
    echo   Phase 1: UNDERSTANDING - Deep analysis of input
    echo   Phase 2: CHARACTERS - Develop each character with quality gates
    echo   Phase 3: ENVIRONMENTS - Develop each location with quality gates
    echo   Phase 4: SEQUENCES - Build visual sequences with frames
    echo   Phase 5: COMPILATION - Final STORY_DOCUMENT assembly
    echo.
    echo   Quality Threshold: 75/100 (auto-revises if below)
    echo   Max Iterations: 3 per phase
    echo.
    "%PYTHON%" "%SCRIPTS%\prometheus_writer.py" "%selected_project%" --from-script --yes
    if errorlevel 1 goto ingest_error
    echo.
    echo   Now running Beat Writer and Prompt Configurator...
    echo.
    "%PYTHON%" "%SCRIPTS%\beat_writer.py" "%selected_project%" --api gemini
    if errorlevel 1 goto ingest_error
    "%PYTHON%" "%SCRIPTS%\prompt_configurator.py" "%selected_project%" --api gemini
    if errorlevel 1 goto ingest_error

    :: Update last ingest marker
    echo %date% %time% > "%LAST_INGEST%"
    echo.
    echo ============================================================
    echo   PROMETHEUS INGESTION COMPLETE
    echo ============================================================
    pause
    goto project_menu
)

if "%ing_choice%"=="2" (
    echo.
    echo ============================================================
    echo   STEP 1/2: Beat Writer (Shot Outline)
    echo ============================================================
    "%PYTHON%" "%SCRIPTS%\beat_writer.py" "%selected_project%" --api gemini
    if errorlevel 1 goto ingest_error
    echo.
    echo ============================================================
    echo   STEP 2/2: Prompt Configurator
    echo ============================================================
    "%PYTHON%" "%SCRIPTS%\prompt_configurator.py" "%selected_project%" --api gemini
    if errorlevel 1 goto ingest_error

    :: Update last ingest marker
    echo %date% %time% > "%LAST_INGEST%"
    echo.
    echo ============================================================
    echo   LEGACY INGESTION COMPLETE
    echo ============================================================
    pause
    goto project_menu
)

goto ingest_script

:ingest_error
echo.
echo   [!] Ingestion step failed. Check output above.
pause
goto project_menu

:: ============================================================
:: GENERATOR SELECTION
:: ============================================================
:select_generator
cls
echo.
echo ============================================================
echo   SELECT IMAGE GENERATOR
echo ============================================================
echo.
echo   [1] Nano Banana Pro (Gemini)
echo   [2] Seedream 4.0 (Together.ai)
echo.

set /p gen_choice="Select [1]: "

if "%gen_choice%"=="" set "gen_choice=1"
if "%gen_choice%"=="1" set "generator=nano_banana"
if "%gen_choice%"=="2" set "generator=seedream"

goto :eof

:: ============================================================
:: STORYBOARD GENERATE (Full Pipeline)
:: ============================================================
:storyboard_generate
call :select_generator
cls
echo.
echo ============================================================
echo   GENERATE STORYBOARD - %selected_project%
echo ============================================================
echo.
echo   GENERATE creates a fresh storyboard from scratch:
echo.
echo   Step 1: Generate all frames from Storyboard_Prompts.txt
echo   Step 2: Run Quality Check (analyzes + regenerates flagged frames)
echo.
echo   Generator: %generator%
echo.
echo   [1] Full Generate (All Steps)
echo   [2] Quality Check Only (on existing images)
echo   [B] Back
echo.
set /p sb_choice="Select: "

if /i "%sb_choice%"=="b" goto project_menu
if /i "%sb_choice%"=="B" goto project_menu

if "%sb_choice%"=="1" (
    echo.
    echo ============================================================
    echo   STEP 1/2: Generating storyboard with %generator%...
    echo ============================================================
    "%PYTHON%" "%SCRIPTS%\generate_storyboard.py" "%selected_project%" --yes
    echo.
    echo ============================================================
    echo   STEP 2/2: Running Quality Check...
    echo ============================================================
    "%PYTHON%" "%SCRIPTS%\quality_check.py" "%selected_project%"
    echo.
    echo ============================================================
    echo   COMPLETE
    echo ============================================================
    pause
    goto project_menu
)

if "%sb_choice%"=="2" (
    echo.
    echo Running 2-Pass Quality Check on existing images...
    echo   Pass 1: Character Analysis
    echo   Pass 2: Environment/Continuity Analysis
    echo   Regeneration: Nano Banana Pro
    echo.
    "%PYTHON%" "%SCRIPTS%\quality_check.py" "%selected_project%"
    pause
    goto project_menu
)

goto storyboard_generate

:: ============================================================
:: STORYBOARD EDIT (Modify Story/Characters)
:: ============================================================
:storyboard_edit
cls
echo.
echo ============================================================
echo   EDIT STORYBOARD - %selected_project%
echo ============================================================
echo.
echo   EDIT modifies story/character documents and regenerates
echo   only the affected frames on the current storyboard.
echo.
echo   Workflow:
echo   1. You describe the change you want to make
echo   2. Claude/Gemini updates STORY_DOCUMENT.md and character configs
echo   3. System identifies affected frames
echo   4. Only affected frames are regenerated with Nano Banana
echo.
echo   [1] Enter Edit Mode (Interactive)
echo   [B] Back
echo.
set /p edit_choice="Select: "

if /i "%edit_choice%"=="b" goto project_menu
if /i "%edit_choice%"=="B" goto project_menu

if "%edit_choice%"=="1" (
    echo.
    "%PYTHON%" "%SCRIPTS%\story_editor.py" "%selected_project%"
    pause
    goto project_menu
)

goto storyboard_edit

:: ============================================================
:: UTILITIES
:: ============================================================
:moodboard_mosaic
cls
echo.
echo Running Moodboard Mosaic on %selected_project%...
echo.
"%PYTHON%" "%SCRIPTS%\moodboard_mosaic.py" "%selected_project%"
pause
goto project_menu

:extract_characters
cls
echo.
echo ============================================================
echo   EXTRACT CHARACTERS - %selected_project%
echo ============================================================
echo.
echo This will scan Storyboard_Prompts.txt for [TAG] markers and:
echo   1. Create folders for each character and environment tag
echo   2. Populate empty folders with storyboard images (fallback)
echo   3. Scan folders for user-provided reference images
echo   4. Use Gemini to analyze prompts + images for visual descriptions
echo   5. Generate multi-angle shots using Nano Banana:
echo      - Characters: 16:9 multi-angle shots (head/body rotations)
echo      - Environments: 16:9 multi-angle location shots
echo   6. Run character labeler to update character_config.json
echo.
echo TIP: Add your own reference images to character/environment folders
echo      BEFORE running this to use them as input for generation.
echo.
echo Options:
echo   [1] Extract and Label Only (no image generation)
echo   [2] Extract, Generate Sheets, and Label (uses Nano Banana API)
echo   [0] Cancel
echo.
set /p ec_choice="Select [1]: "
if "%ec_choice%"=="" set ec_choice=1
if "%ec_choice%"=="0" goto project_menu
if "%ec_choice%"=="2" (
    "%PYTHON%" "%SCRIPTS%\extract_characters.py" "%selected_project%" --generate-sheets
) else (
    "%PYTHON%" "%SCRIPTS%\extract_characters.py" "%selected_project%"
)
pause
goto project_menu

:end
echo.
echo Goodbye!
exit /b 0

