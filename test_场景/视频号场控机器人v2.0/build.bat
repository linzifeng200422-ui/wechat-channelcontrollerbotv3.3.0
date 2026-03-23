@echo off
chcp 65001 >nul
title 视频号场控机器人 - 创建发行包

REM ==============================
REM 视频号场控机器人 — Windows 打包脚本
REM 输出：dist\视频号场控机器人v2.0.zip
REM ==============================

set VERSION=v2.0
set PKG_NAME=视频号场控机器人%VERSION%
set SCRIPT_DIR=%~dp0
set DIST_DIR=%SCRIPT_DIR%dist
set TEMP_DIR=%TEMP%\%PKG_NAME%

echo 📦 创建发行包 %PKG_NAME%...

REM 清理旧的
if exist "%TEMP_DIR%" rd /s /q "%TEMP_DIR%"
if exist "%DIST_DIR%\%PKG_NAME%.zip" del /q "%DIST_DIR%\%PKG_NAME%.zip"
if not exist "%DIST_DIR%" mkdir "%DIST_DIR%"

REM 创建临时目录
mkdir "%TEMP_DIR%"

REM 复制项目文件（排除不需要的）
echo 正在复制文件...
robocopy "%SCRIPT_DIR%" "%TEMP_DIR%" /E /XD venv .venv build dist .git __pycache__ .idea .vscode /XF *.pyc *.pyo *.spec .env .DS_Store *.log test_*.py probe_*.py locate_*.py >nul 2>&1

REM 用 PowerShell 压缩
echo 正在压缩...
powershell -NoProfile -Command "Compress-Archive -Path '%TEMP_DIR%' -DestinationPath '%DIST_DIR%\%PKG_NAME%.zip' -Force"

REM 清理临时目录
rd /s /q "%TEMP_DIR%"

echo.
echo ✅ 发行包已创建：
echo    📁 %DIST_DIR%\%PKG_NAME%.zip
echo.
echo 📋 分发给他人后的使用流程：
echo    1. 解压 %PKG_NAME%.zip
echo    2. 双击 setup.bat — 自动安装所有依赖
echo    3. 编辑 .env — 填写 API Key 和微信昵称
echo    4. 双击 start.bat — 启动机器人
echo.
pause
