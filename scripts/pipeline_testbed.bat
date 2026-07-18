@echo off
setlocal
set "REPO_ROOT=%~dp0.."
pushd "%REPO_ROOT%"

if exist "%REPO_ROOT%\venv\Scripts\python.exe" (
  "%REPO_ROOT%\venv\Scripts\python.exe" -m pipeline.testbed %*
  set "EXIT_CODE=%ERRORLEVEL%"
) else if exist "%REPO_ROOT%\.venv\Scripts\python.exe" (
  "%REPO_ROOT%\.venv\Scripts\python.exe" -m pipeline.testbed %*
  set "EXIT_CODE=%ERRORLEVEL%"
) else (
  python -m pipeline.testbed %*
  set "EXIT_CODE=%ERRORLEVEL%"
)

popd
exit /b %EXIT_CODE%
