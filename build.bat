@echo off
chcp 65001 >nul 2>nul
title [Build] Video Bot v2.1

REM ==============================
REM Video Bot - Windows Build Script
REM Output: dist\VideoBot_v2.1.zip
REM ==============================

set VERSION=v2.1
set "PKG_NAME=视频号场控机器人%VERSION%"
set SCRIPT_DIR=%~dp0
set DIST_DIR=%SCRIPT_DIR%dist
set TEMP_DIR=%TEMP%\%PKG_NAME%

echo [BUILD] Creating release package %PKG_NAME%...

REM Clean old files
if exist "%TEMP_DIR%" rd /s /q "%TEMP_DIR%"
if exist "%DIST_DIR%\%PKG_NAME%.zip" del /q "%DIST_DIR%\%PKG_NAME%.zip"
if not exist "%DIST_DIR%" mkdir "%DIST_DIR%"

REM Create temp dir
mkdir "%TEMP_DIR%"

REM Copy project files (exclude unnecessary)
echo Copying files...
robocopy "%SCRIPT_DIR%" "%TEMP_DIR%" /E /XD venv .venv build dist .git __pycache__ .idea .vscode test_* tests wheels /XF *.pyc *.pyo *.spec .DS_Store *.log test_*.py probe_*.py locate_*.py .env .env.enc .uia2_installed >nul 2>&1

REM Compress with PowerShell
echo Compressing...
powershell -NoProfile -Command "Compress-Archive -Path '%TEMP_DIR%' -DestinationPath '%DIST_DIR%\%PKG_NAME%.zip' -Force"

REM Cleanup
rd /s /q "%TEMP_DIR%"

echo.
echo ========================================
echo   Build Complete!
echo   Output: %DIST_DIR%\%PKG_NAME%.zip
echo ========================================
echo.
echo   Distribution steps:
echo     1. Unzip %PKG_NAME%.zip
echo     2. Run setup.bat - installs dependencies
echo     3. Run start.bat - launches the bot
echo ========================================
echo.
pause
