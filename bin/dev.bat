@echo off
setlocal EnableDelayedExpansion
rem ---------------------------------------------------------------------------
rem  Morpheus Wire local dev launcher.
rem
rem  One entry point for humans and agents. Runs the same four services the
rem  deployed site runs, on fixed ports, so a local browser behaves like
rem  app.morpheuswire.io.
rem
rem     studio   :5173   Vite dev server (the UI you open)
rem     gateway  :3000   web.gateway      - the API the UI calls
rem     sidecar  :8002   web.sidecar_app  - per-project runtime (/runtime/*)
rem     worker   :8001   pipeline worker health endpoint
rem
rem  Ports are pinned here on purpose, and deliberately avoid 8000.
rem  gateway, sidecar and SW_SERVER_URL all used to default to 8000, so with no
rem  env set two of our own services raced for one port. Worse, 8000 is usually
rem  already taken on a dev box -- Docker Desktop squats it and answers /health
rem  with a 200, so a health check passes while every sidecar call quietly
rem  reaches Docker. That is the "dev servers are weird and won't connect"
rem  failure. `bin\dev.bat doctor` now names whatever owns each port.
rem
rem  Usage:
rem     bin\dev.bat              start everything
rem     bin\dev.bat ui           studio + gateway + sidecar (no worker)
rem     bin\dev.bat gateway      one service only
rem     bin\dev.bat sidecar
rem     bin\dev.bat worker
rem     bin\dev.bat studio
rem     bin\dev.bat status       what is listening, and is it healthy
rem     bin\dev.bat stop         kill everything on the dev ports
rem     bin\dev.bat doctor       check prerequisites without starting anything
rem     bin\dev.bat logs         show the newest log files
rem ---------------------------------------------------------------------------

set "REPO=%~dp0.."
pushd "%REPO%" >nul
set "REPO=%CD%"

set "STUDIO_PORT=5173"
set "WEB_PORT=3000"
set "SW_PORT=8002"
set "MORPHEUSWIRE_WORKER_HEALTH_PORT=8001"
set "SW_SERVER_URL=http://127.0.0.1:%SW_PORT%"
set "VITE_API_URL=http://127.0.0.1:%WEB_PORT%"
set "MORPHEUSWIRE_DEV_LOG_DIR=%REPO%\.dev-logs"

set "CMD=%~1"
if "%CMD%"=="" set "CMD=all"

if /i "%CMD%"=="status" goto :status
if /i "%CMD%"=="stop"   goto :stop
if /i "%CMD%"=="doctor" goto :doctor
if /i "%CMD%"=="logs"   goto :logs

call :doctor_core
if errorlevel 1 (
  echo.
  echo [dev] Prerequisites failed. Nothing was started. Fix the above, or run:
  echo       bin\dev.bat doctor
  popd >nul
  exit /b 1
)

echo.
echo [dev] starting mode=%CMD%
echo [dev]   studio  http://127.0.0.1:%STUDIO_PORT%/?surface=studio
echo [dev]   gateway http://127.0.0.1:%WEB_PORT%
echo [dev]   sidecar http://127.0.0.1:%SW_PORT%
echo [dev]   worker  http://127.0.0.1:%MORPHEUSWIRE_WORKER_HEALTH_PORT%/health
echo [dev]   logs    %MORPHEUSWIRE_DEV_LOG_DIR%
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%REPO%\bin\local-dev.ps1" -Mode %CMD% -SidecarPort %SW_PORT% -GatewayPort %WEB_PORT% -StudioPort %STUDIO_PORT% -WorkerHealthPort %MORPHEUSWIRE_WORKER_HEALTH_PORT%
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
  echo.
  echo [dev] launch FAILED with code %RC%.
  echo [dev] newest logs:
  call :logs_core
  popd >nul
  exit /b %RC%
)

echo.
call :status_core
popd >nul
exit /b 0

rem ---------------------------------------------------------------------------
:doctor
call :doctor_core
set "RC=%ERRORLEVEL%"
popd >nul
exit /b %RC%

:doctor_core
set "FAIL=0"

where python >nul 2>&1
if errorlevel 1 (
  echo [dev] FAIL python not on PATH
  set "FAIL=1"
) else (
  for /f "delims=" %%v in ('python --version 2^>^&1') do echo [dev]  ok  %%v
)

if /i "%CMD%"=="studio" (
  echo [dev]  ok  studio mode uses local files and SQLite; cloud env is not required
) else if not exist "%REPO%\.env.local" (
  if not exist "%REPO%\.env" (
    echo [dev] FAIL no .env.local or .env for the legacy cloud gateway/worker modes
    set "FAIL=1"
  ) else ( echo [dev]  ok  .env )
) else ( echo [dev]  ok  .env.local )

if not exist "%REPO%\apps\morpheus-studio\node_modules" (
  echo [dev] FAIL studio node_modules missing - run: cd apps\morpheus-studio ^&^& npm ci
  set "FAIL=1"
) else ( echo [dev]  ok  studio node_modules )

if not exist "%REPO%\vendors\story_atom\storyatom\__init__.py" (
  echo [dev] WARN vendors/story_atom empty - run: git submodule update --init vendors/story_atom
) else ( echo [dev]  ok  vendors/story_atom )

rem A port already held by something we did not start is the single most common
rem cause of a confusing local session, so name the PID rather than guess.
call :port_owner %WEB_PORT%  gateway
call :port_owner %SW_PORT%   sidecar
call :port_owner %STUDIO_PORT% studio
call :port_owner %MORPHEUSWIRE_WORKER_HEALTH_PORT% worker

exit /b %FAIL%

rem Naming the owning process matters more than the PID. A bare number sends you
rem hunting; "com.docker.backend.exe" tells you instantly that the port is not
rem yours and never was, which is the case this check was written for.
:port_owner
set "P=%~1"
set "ROLE=%~2"
for /f "tokens=5" %%a in ('netstat -ano ^| findstr /r /c:":%P% .*LISTENING"') do (
  for /f "delims=" %%n in ('powershell -NoProfile -Command "(Get-Process -Id %%a -ErrorAction SilentlyContinue).ProcessName" 2^>nul') do (
    echo [dev]  --  :%P% ^(%ROLE%^) held by %%n ^(PID %%a^)
    if /i not "%%n"=="python" if /i not "%%n"=="node" (
      echo [dev]      ^^^> not one of ours. Free the port or re-run with a different one.
    )
  )
  goto :eof
)
goto :eof

rem ---------------------------------------------------------------------------
:status
call :status_core
popd >nul
exit /b 0

:status_core
echo [dev] status
rem Probe the studio at "/" with NO query string. `?surface=studio` survives the
rem batch arg but not the trip through powershell -Command, so the request was
rem malformed and a healthy Vite reported DOWN -- a status that lies, which is
rem the exact failure this script exists to remove. The SPA serves the same
rem index.html at "/", so the query buys the health check nothing.
call :probe "studio " "http://127.0.0.1:%STUDIO_PORT%/"
call :probe "gateway" "http://127.0.0.1:%WEB_PORT%/healthz"
call :probe "sidecar" "http://127.0.0.1:%SW_PORT%/health"
call :probe "worker " "http://127.0.0.1:%MORPHEUSWIRE_WORKER_HEALTH_PORT%/health"
goto :eof

:probe
powershell -NoProfile -Command "try { $r=Invoke-WebRequest -Uri '%~2' -UseBasicParsing -TimeoutSec 3; Write-Host ('[dev]  UP   %~1 ' + $r.StatusCode + '  %~2') } catch { Write-Host '[dev]  DOWN %~1 %~2' }"
goto :eof

rem ---------------------------------------------------------------------------
:stop
echo [dev] stopping services on the dev ports
call :kill_port %STUDIO_PORT% studio
call :kill_port %WEB_PORT% gateway
call :kill_port %SW_PORT% sidecar
call :kill_port %MORPHEUSWIRE_WORKER_HEALTH_PORT% worker
echo [dev] done
popd >nul
exit /b 0

:kill_port
set "P=%~1"
set "ROLE=%~2"
set "HIT=0"
for /f "tokens=5" %%a in ('netstat -ano ^| findstr /r /c:":%P% .*LISTENING"') do (
  echo [dev]   killing %ROLE% on :%P% ^(PID %%a^)
  taskkill /PID %%a /F >nul 2>&1
  set "HIT=1"
)
if "!HIT!"=="0" echo [dev]   %ROLE% :%P% not running
goto :eof

rem ---------------------------------------------------------------------------
:logs
call :logs_core
popd >nul
exit /b 0

:logs_core
if not exist "%MORPHEUSWIRE_DEV_LOG_DIR%" (
  echo [dev] no logs yet at %MORPHEUSWIRE_DEV_LOG_DIR%
  goto :eof
)
powershell -NoProfile -Command "Get-ChildItem -Path '%MORPHEUSWIRE_DEV_LOG_DIR%' -Filter *.log | Sort-Object LastWriteTime -Descending | Select-Object -First 8 | ForEach-Object { Write-Host ('[dev]   ' + $_.LastWriteTime.ToString('HH:mm:ss') + '  ' + $_.Length.ToString().PadLeft(8) + '  ' + $_.FullName) }"
goto :eof
