@echo off
setlocal

cd /d "%~dp0"

echo [PRPilot] Working directory: %CD%

where python >nul 2>nul
if errorlevel 1 (
    echo [PRPilot] Python was not found. Please install Python 3.11+ and add it to PATH.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [PRPilot] Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [PRPilot] Failed to create virtual environment.
        pause
        exit /b 1
    )
)

set "PY=.venv\Scripts\python.exe"

echo [PRPilot] Installing dependencies...
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [PRPilot] Dependency installation failed. The GUI will still open, but analysis may fail until dependencies are installed.
    timeout /t 3 >nul
)

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo [PRPilot] Created .env from .env.example.
)

echo [PRPilot] Starting GUI...
"%PY%" gui.py

echo.
echo [PRPilot] GUI closed.
