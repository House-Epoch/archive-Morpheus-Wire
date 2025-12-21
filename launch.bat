@echo off
REM ============================================
REM Lucid Lines AI - Launch Script
REM Starts both frontend and backend servers
REM ============================================

echo.
echo ============================================
echo    Lucid Lines AI - Starting Services
echo ============================================
echo.

REM Get the directory where this script is located
set SCRIPT_DIR=%~dp0

REM Start Backend (FastAPI with uvicorn)
echo [1/2] Starting Backend Server (FastAPI)...
start "Lucid Lines - Backend" cmd /k "cd /d %SCRIPT_DIR% && python -m uvicorn src.backend.main:app --host 0.0.0.0 --port 8000 --reload"

REM Wait a moment for backend to initialize
timeout /t 2 /nobreak > nul

REM Start Frontend (Next.js)
echo [2/2] Starting Frontend Server (Next.js)...
start "Lucid Lines - Frontend" cmd /k "cd /d %SCRIPT_DIR%src\frontend && npm run dev"

echo.
echo ============================================
echo    Services Starting...
echo ============================================
echo.
echo    Backend:  http://localhost:8000
echo    API Docs: http://localhost:8000/docs
echo    Frontend: http://localhost:3000
echo.
echo    Close the terminal windows to stop the servers.
echo ============================================
echo.

REM Wait for user input before closing this window
pause

