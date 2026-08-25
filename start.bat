@echo off
setlocal enabledelayedexpansion

:: Force working directory to the directory where this batch file is located
cd /d "%~dp0"

title Meta Business Suite Automation - Local Runner

echo ======================================================
echo    Meta Business Suite Ad Account Automation System
echo ======================================================
echo [INFO] Current directory: %CD%
echo.

:: 1. Check Python installation
python --version >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Python is not installed or not in your PATH.
    echo Please install Python 3.12 or newer from https://www.python.org/
    echo Make sure to check "Add Python to PATH" during installation.
    pause
    exit /b 1
)

for /f "tokens=*" %%v in ('python --version') do echo [INFO] Found %%v

:: 2. Check or create virtual environment
if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creating Python virtual environment in .venv...
    python -m venv .venv
    if %ERRORLEVEL% NEQ 0 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
)

:: 3. Ensure required directories exist
if not exist "data\chrome-profile" mkdir data\chrome-profile
if not exist "logs\screenshots" mkdir logs\screenshots

:: 4. Verify and install dependencies using venv python
echo [INFO] Verifying dependencies in virtual environment...
.venv\Scripts\python.exe -m pip install -r requirements.txt >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [WARN] Upgrading pip and reinstalling requirements...
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)

:: 5. Terminate any previous process holding port 8787
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":8787" ^| findstr "LISTENING"') do (
    if not "%%a"=="" (
        echo [INFO] Releasing port 8787 ^(terminating previous instance PID %%a^)...
        taskkill /F /PID %%a >nul 2>&1
    )
)

:: 6. Create default .env if missing
if not exist ".env" (
    echo [INFO] Creating .env from .env.example...
    copy .env.example .env >nul
)

:: 7. Launch browser dashboard after 2.5 seconds in background
start "" cmd /c "timeout /t 3 /nobreak >nul & start http://127.0.0.1:8787"

:: 8. Start the FastAPI local server with the venv python
echo.
echo ======================================================
echo  Dashboard running at: http://127.0.0.1:8787
echo  Press Ctrl+C in this console window to stop the server
echo ======================================================
echo.

.venv\Scripts\python.exe main.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] The server stopped unexpectedly with code %ERRORLEVEL%.
    pause
)
