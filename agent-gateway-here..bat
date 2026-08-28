@echo off
setlocal
cd /d "%~dp0"

REM Root-level agent entrypoint for the live, database-connected local gateway.
REM The canonical launcher remains in bin so both human and agent workflows
REM share the same ports, health checks, environment loading, and logs.
call "%~dp0bin\dev.bat" %*
exit /b %ERRORLEVEL%
