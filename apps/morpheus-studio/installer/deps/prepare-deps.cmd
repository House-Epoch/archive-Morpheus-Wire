@echo off
rem Morpheus Wire: make sure Node.js and npm exist for the agent CLIs that install through npm
rem (Codex, Gemini, Higgsfield), and that their folders are on the user PATH.
rem Pure CMD, idempotent, safe to run again. Used by the installer and by one-click CLI setup.
rem
rem   prepare-deps.cmd machine|user [--dry-run]
rem
rem   machine  official Node.js LTS .msi (needs an elevated caller, like a per-machine install)
rem   user     official Node.js LTS .zip into %LOCALAPPDATA%\Programs\nodejs (no admin rights)
rem
rem Every download comes from nodejs.org and is checked against its SHA-256 before use.
rem Only the user PATH (HKCU) is edited; the system PATH is left to the Node.js .msi itself.
rem Exit codes: 0 ready, 10 download failed, 11 checksum mismatch, 12 install failed, 13 PATH write failed.
setlocal EnableExtensions EnableDelayedExpansion

set "SCOPE=%~1"
if /i not "%SCOPE%"=="machine" set "SCOPE=user"
set "DRY="
if /i "%~2"=="--dry-run" set "DRY=1"
rem Tests point MW_ENV_KEY at a scratch key so the real PATH is never touched.
if not defined MW_ENV_KEY set "MW_ENV_KEY=HKCU\Environment"
rem Windows tools by full path, so a PATH with Git or MSYS tools first (GNU tar reads C:\ as a host) changes nothing.
set "SYS=%SystemRoot%\System32"
set "NODE_LINE=latest-v24.x"
set "USER_NODE=%LOCALAPPDATA%\Programs\nodejs"
set "MACHINE_NODE=%ProgramFiles%\nodejs"
set "NPM_GLOBAL=%APPDATA%\npm"
set "WORK=%TEMP%\morpheus-deps"
set "NODE_DIR="
set "PATH_CHANGED="

echo [deps] scope=%SCOPE%
if defined DRY echo [deps] dry run: only the checksum list is fetched; nothing is installed or written

rem ---- 1. Is npm already here? -----------------------------------------------------------
set "NPM="
for /f "delims=" %%N in ('%SYS%\where.exe npm.cmd 2^>nul') do if not defined NPM set "NPM=%%N"
if not defined NPM if exist "%MACHINE_NODE%\npm.cmd" set "NPM=%MACHINE_NODE%\npm.cmd"
if not defined NPM if exist "%USER_NODE%\npm.cmd" set "NPM=%USER_NODE%\npm.cmd"
if not defined NPM goto :install_node
for %%F in ("!NPM!") do set "NODE_DIR=%%~dpF"
set "NODE_DIR=!NODE_DIR:~0,-1!"
echo [deps] npm found: !NPM!
goto :path

rem ---- 2. Download the current LTS from nodejs.org and verify it ------------------------
:install_node
echo [deps] npm not found; fetching Node.js %NODE_LINE% from nodejs.org
if not exist "%WORK%" mkdir "%WORK%"
%SYS%\curl.exe -fsSL --retry 3 "https://nodejs.org/dist/%NODE_LINE%/SHASUMS256.txt" -o "%WORK%\SHASUMS256.txt"
if errorlevel 1 goto :fail_download
set "PATTERN=-win-x64.zip"
if /i "%SCOPE%"=="machine" set "PATTERN=-x64.msi"
set "FILE="
set "SUM="
for /f "tokens=1,2" %%A in ('findstr /c:"%PATTERN%" "%WORK%\SHASUMS256.txt"') do set "SUM=%%A" & set "FILE=%%B"
if not defined FILE goto :fail_download
echo [deps] package=!FILE! sha256=!SUM!
if defined DRY goto :path

%SYS%\curl.exe -fsSL --retry 3 "https://nodejs.org/dist/%NODE_LINE%/!FILE!" -o "%WORK%\!FILE!"
if errorlevel 1 goto :fail_download
set "GOT="
for /f "skip=1 delims=" %%H in ('%SYS%\certutil.exe -hashfile "%WORK%\!FILE!" SHA256') do if not defined GOT set "GOT=%%H"
set "GOT=!GOT: =!"
if /i not "!GOT!"=="!SUM!" goto :fail_checksum
echo [deps] checksum ok

if /i "%SCOPE%"=="machine" goto :install_msi

rem User scope: unpack the .zip; no admin rights, nothing registered with Windows Installer.
rem Reaching here means the folder has no npm.cmd, so any folder there is a broken leftover.
if exist "%USER_NODE%" rmdir /s /q "%USER_NODE%"
if not exist "%LOCALAPPDATA%\Programs" mkdir "%LOCALAPPDATA%\Programs"
%SYS%\tar.exe -xf "%WORK%\!FILE!" -C "%WORK%"
if errorlevel 1 goto :fail_install
set "UNPACKED=!FILE:.zip=!"
move "%WORK%\!UNPACKED!" "%USER_NODE%" >nul
if errorlevel 1 goto :fail_install
set "NODE_DIR=%USER_NODE%"
goto :installed

:install_msi
%SYS%\msiexec.exe /i "%WORK%\!FILE!" /qn /norestart
set "RC=!ERRORLEVEL!"
if not "!RC!"=="0" if not "!RC!"=="3010" goto :fail_install
set "NODE_DIR=%MACHINE_NODE%"

:installed
del /q "%WORK%\!FILE!" >nul 2>nul
if not exist "!NODE_DIR!\npm.cmd" goto :fail_install
echo [deps] Node.js installed: !NODE_DIR!

rem ---- 3. PATH: Node, npm's global folder, and the folder the CLI installers use ---------
:path
call :npm_prefix
if defined NODE_DIR call :add_user_path "!NODE_DIR!"
if errorlevel 1 goto :fail_path
if not defined DRY if not exist "%NPM_GLOBAL%" mkdir "%NPM_GLOBAL%"
call :add_user_path "%NPM_GLOBAL%"
if errorlevel 1 goto :fail_path
call :add_user_path "%USERPROFILE%\.local\bin"
if errorlevel 1 goto :fail_path
if not defined PATH_CHANGED goto :done
if /i not "%MW_ENV_KEY%"=="HKCU\Environment" goto :done
rem reg.exe does not announce the change; setx does, so windows opened from now on see it.
%SYS%\setx.exe MORPHEUS_PATH_REFRESH 1 >nul
%SYS%\reg.exe delete "HKCU\Environment" /v MORPHEUS_PATH_REFRESH /f >nul 2>nul

:done
echo [deps] ready
exit /b 0

rem The Node.js .zip has no built-in npmrc, so npm would put global CLIs inside the Node folder.
rem Point it at %APPDATA%\npm, as the .msi does, so every CLI lands in the same place.
:npm_prefix
if defined DRY exit /b 0
if not exist "%USER_NODE%\node_modules\npm\" exit /b 0
if exist "%USER_NODE%\node_modules\npm\npmrc" exit /b 0
>"%USER_NODE%\node_modules\npm\npmrc" echo prefix=${APPDATA}\npm
echo [deps] npm global folder: %NPM_GLOBAL%
exit /b 0

rem Append %1 to the user PATH unless the user or system PATH already has it.
:add_user_path
set "D=%~1"
if "!D:~-1!"=="\" set "D=!D:~0,-1!"
set "U="
set "UT=REG_EXPAND_SZ"
for /f "skip=2 tokens=1,2,*" %%A in ('%SYS%\reg.exe query "%MW_ENV_KEY%" /v Path 2^>nul') do if /i "%%A"=="Path" set "UT=%%B" & set "U=%%C"
set "M="
for /f "skip=2 tokens=1,2,*" %%A in ('%SYS%\reg.exe query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v Path 2^>nul') do if /i "%%A"=="Path" set "M=%%C"
rem Compare expanded values (%USERPROFILE%\... and C:\Users\...\ are the same folder).
call set "ALL=;%M%;%U%;"
set "ALL=!ALL:\;=;!"
if /i not "!ALL:;%D%;=!"=="!ALL!" exit /b 0
set "NEW=%D%"
if defined U set "NEW=!U!;%D%"
if defined U if "!U:~-1!"==";" set "NEW=!U!%D%"
if not defined DRY goto :write_path
echo [deps] would add to user PATH: !D!
exit /b 0
:write_path
%SYS%\reg.exe add "%MW_ENV_KEY%" /v Path /t !UT! /d "!NEW!" /f >nul
if errorlevel 1 exit /b 1
echo [deps] added to user PATH: !D!
set "PATH_CHANGED=1"
exit /b 0

:fail_download
echo [deps] error=could not download Node.js from nodejs.org
exit /b 10
:fail_checksum
echo [deps] error=Node.js download failed its SHA-256 check; nothing was installed
del /q "%WORK%\!FILE!" >nul 2>nul
exit /b 11
:fail_install
echo [deps] error=Node.js did not install
exit /b 12
:fail_path
echo [deps] error=could not update the user PATH
exit /b 13
