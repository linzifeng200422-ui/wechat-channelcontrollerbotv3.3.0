@echo off
chcp 65001 >nul 2>nul
title [Build] Win Portable Package

echo.
echo ========================================
echo   Building Win Portable Package
echo   (includes all dependencies offline)
echo ========================================
echo.

set SCRIPT_DIR=%~dp0
set WHEELS_DIR=%SCRIPT_DIR%wheels
set DIST_DIR=%SCRIPT_DIR%dist

REM ---------- 1. Check venv exists ----------
if not exist "venv" (
    echo [ERROR] venv not found! Run setup.bat first.
    pause
    exit /b 1
)

REM ---------- 2. Download all wheels locally ----------
echo [1/3] Downloading all package wheels to wheels/ folder...
echo   This may take a while on first run...
echo.
if exist "%WHEELS_DIR%" rd /s /q "%WHEELS_DIR%"
mkdir "%WHEELS_DIR%"

call venv\Scripts\activate.bat
pip download -r requirements.txt -d "%WHEELS_DIR%" --prefer-binary
echo.
echo   OK: All wheels downloaded to wheels/

REM ---------- 3. Create portable zip ----------
echo.
echo [2/3] Creating portable zip...
if not exist "%DIST_DIR%" mkdir "%DIST_DIR%"

set "PKG_NAME=视频号场控机器人_v2.1_Win_Portable"
set TEMP_DIR=%TEMP%\%PKG_NAME%

if exist "%TEMP_DIR%" rd /s /q "%TEMP_DIR%"
mkdir "%TEMP_DIR%"

REM Copy project files (exclude venv, dist, git, tests, build artifacts)
echo   Copying project files...
robocopy "%SCRIPT_DIR%" "%TEMP_DIR%" /E /XD venv .venv build dist .git __pycache__ .idea .vscode test_* tests /XF *.pyc *.pyo *.spec .DS_Store *.log test_*.py probe_*.py locate_*.py .env .env.enc .uia2_installed browser_test_final.png >nul 2>&1

echo   Compressing (this takes a minute)...
if exist "%DIST_DIR%\%PKG_NAME%.zip" del /q "%DIST_DIR%\%PKG_NAME%.zip"
powershell -NoProfile -Command "Compress-Archive -Path '%TEMP_DIR%' -DestinationPath '%DIST_DIR%\%PKG_NAME%.zip' -Force"

rd /s /q "%TEMP_DIR%"

REM ---------- 4. Show result ----------
echo.
echo [3/3] Done!
echo.
echo ========================================
echo   Portable package created:
echo   %DIST_DIR%\%PKG_NAME%.zip
echo.
echo   Customer usage:
echo     1. Unzip
echo     2. Run setup.bat (installs from local, no internet needed)
echo     3. Run start.bat
echo ========================================
echo.
pause
