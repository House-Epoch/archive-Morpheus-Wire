@echo off
:: PROMETHEUS DIRECTOR GUI - Quick Launcher

if not defined PYTHON (
    set "PYTHON=C:\Users\Nikoles\AppData\Local\Programs\Python\Python314\python.exe"
)

set "SCRIPTS=%~dp0scripts"

echo Starting Prometheus Director GUI...
"%PYTHON%" "%SCRIPTS%\gui\main.py"

pause >nul

