@echo off
setlocal
pushd "%~dp0\..\.."
python scripts\build_architecture_reports.py %*
set EXIT_CODE=%ERRORLEVEL%
popd
exit /b %EXIT_CODE%
