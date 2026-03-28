@echo off
chcp 65001 >nul 2>nul
title Video Bot v2.2.9

REM ---------- Pre-checks ----------
if not exist "venv\Scripts\python.exe" (
    echo [ERROR] venv not found! Please run setup.bat first.
    pause
    exit /b 1
)
if not exist ".env" (
    echo [ERROR] .env not found! Please run setup.bat first.
    pause
    exit /b 1
)

REM ---------- Setup bundled ADB ----------
set "SCRIPT_DIR=%~dp0"
set "PATH=%SCRIPT_DIR%platform-tools;%PATH%"

REM ---------- Connect ADB ----------
for /f "tokens=1,* delims==" %%a in ('findstr /b "ADB_DEVICE" .env 2^>nul') do set "ADB_DEVICE=%%b"
if "%ADB_DEVICE%"=="" set "ADB_DEVICE=127.0.0.1:16384"

echo [ADB] Connecting to '%ADB_DEVICE%' ...
adb connect %ADB_DEVICE% >nul 2>&1
adb -s %ADB_DEVICE% get-state >nul 2>&1
if errorlevel 1 (
    echo [WARN] ADB not connected. Make sure MuMu emulator is running.
) else (
    echo [OK] ADB connected
)

REM ---------- Launch ----------
echo.
echo ========================================
echo   Video Bot v2.2.9 Starting...
echo   Web UI: http://localhost:8080
echo   Close this window to stop the bot
echo ========================================
echo.

venv\Scripts\python.exe main_gui.py %1

pause
