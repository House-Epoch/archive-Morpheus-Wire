@echo off
setlocal
cd /d "%~dp0.."

REM Morpheus Wire Windows launcher.
REM The PowerShell helper handles dotenv loading and process startup safely.
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0local-dev.ps1" %*
exit /b %ERRORLEVEL%
