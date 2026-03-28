@echo off
chcp 65001 >nul 2>nul
title [Setup] Video Bot v2.2.9

echo.
echo ========================================
echo   Video Bot v2.2.9 - Setup
echo ========================================
echo.

REM ---------- 0. Setup bundled ADB ----------
echo [0/4] Setting up bundled ADB...
set "SCRIPT_DIR=%~dp0"
set "PATH=%SCRIPT_DIR%platform-tools;%PATH%"
if exist "%SCRIPT_DIR%platform-tools\adb.exe" (
    echo   OK: Using bundled ADB
) else (
    echo   [WARN] Bundled ADB not found in platform-tools folder
)

REM ---------- 1. Check Python ----------
echo [1/4] Checking Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found!
    echo   Please install Python 3.10+
    echo   Download: https://www.python.org/downloads/
    echo   IMPORTANT: Check "Add Python to PATH" during install
    pause
    exit /b 1
)
for /f "tokens=2" %%i in ('python --version 2^>^&1') do echo   OK: Python %%i

REM ---------- 2. Check ADB ----------
echo [2/4] Checking ADB...
adb version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] ADB still not working
    pause
    exit /b 1
)
echo   OK: ADB ready

REM ---------- 3. Create venv ----------
echo [3/4] Creating Python venv...
if not exist "venv" (
    python -m venv venv
    echo   OK: venv created
) else (
    echo   OK: venv already exists, skipping
)

REM ---------- 4. Install dependencies ----------
echo.
echo [4/4] Installing Python packages...
echo   This will download about 2.5GB, please wait...
echo   ============================================
echo.
REM Determine which requirements file to use
set "REQ_FILE=requirements.txt"
if exist "%SCRIPT_DIR%requirements_win.txt" set "REQ_FILE=requirements_win.txt"
echo   Using %REQ_FILE%
echo.
venv\Scripts\pip.exe install --upgrade pip
echo.
echo   --- Installing packages (progress shown below) ---
echo.
if exist "%SCRIPT_DIR%wheels" (
    echo   [OFFLINE] Installing from local wheels folder...
    venv\Scripts\pip.exe install --no-index --find-links "%SCRIPT_DIR%wheels" -r %REQ_FILE%
) else (
    echo   [ONLINE] Downloading from internet...
    venv\Scripts\pip.exe install -r %REQ_FILE% --extra-index-url https://download.pytorch.org/whl/cpu --progress-bar on
)
echo.
echo   OK: All packages installed!

REM ---------- 5. Check .env ----------
if not exist ".env" (
    echo.
    echo [WARN] No .env file found!
    echo   Copying .env.example to .env ...
    if exist ".env.example" (
        copy .env.example .env >nul
        echo   Please edit .env and fill in your config
    ) else (
        echo   [ERROR] .env.example not found!
        echo   Please create a .env file manually with your config
    )
) else (
    echo   OK: .env config exists
)

echo.
echo ========================================
echo   Setup Complete!
echo ========================================
echo.
echo   Next steps:
echo     1. Open MuMu emulator, login WeChat
echo     2. Double-click start.bat to launch
echo ========================================
echo.
pause
