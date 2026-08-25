@echo off
setlocal enabledelayedexpansion

:: Force working directory to the directory where this batch file is located
cd /d "%~dp0"

title Meta Ad Account Automation - Telegram Bot Runner

echo ======================================================
echo    Meta Ad Account Automation - Telegram Bot Runner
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
if not exist "data\profiles" mkdir data\profiles
if not exist "data\chrome-profile" mkdir data\chrome-profile
if not exist "logs\screenshots" mkdir logs\screenshots

:: 4. Verify and install dependencies using venv python
echo [INFO] Verifying dependencies in virtual environment...
.venv\Scripts\python.exe -m pip install -r requirements.txt >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [WARN] Installing requirements...
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)

:: 5. Create default .env if missing
if not exist ".env" (
    echo [INFO] Creating .env from .env.example...
    copy .env.example .env >nul
    echo.
    echo [IMPORTANT] Created new .env file.
    echo Please edit .env to set your TELEGRAM_BOT_TOKEN before running!
    echo.
)

:: 6. Check if TELEGRAM_BOT_TOKEN is set
findstr /B /C:"TELEGRAM_BOT_TOKEN=" .env | findstr /V "TELEGRAM_BOT_TOKEN=$" >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [WARNING] TELEGRAM_BOT_TOKEN appears empty in .env.
    echo Please set your bot token in .env and run this script again.
    echo.
)

echo.
echo ======================================================
echo  Starting Telegram Bot...
echo  Press Ctrl+C in this console window to stop the bot.
echo ======================================================
echo.

.venv\Scripts\python.exe bot.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] The bot stopped with exit code %ERRORLEVEL%.
    pause
)
