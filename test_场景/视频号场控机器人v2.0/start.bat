@echo off
chcp 65001 >nul
title 视频号场控机器人

REM ---------- 前置检查 ----------
if not exist "venv" (
    echo ❌ 未找到 venv，请先运行 setup.bat 安装
    pause
    exit /b 1
)
if not exist ".env" (
    echo ❌ 未找到 .env 配置文件，请先运行 setup.bat
    pause
    exit /b 1
)

REM ---------- 检查 ADB 连接 ----------
for /f "tokens=1,* delims==" %%a in ('findstr /b "ADB_DEVICE" .env 2^>nul') do set ADB_DEVICE=%%b
if "%ADB_DEVICE%"=="" set ADB_DEVICE=127.0.0.1:16384

echo 🔌 连接 ADB 设备 %ADB_DEVICE% ...
adb connect %ADB_DEVICE% >nul 2>&1
adb -s %ADB_DEVICE% get-state >nul 2>&1
if errorlevel 1 (
    echo    ⚠️  ADB 未连接，请确保 MuMu 模拟器已启动
) else (
    echo    ✅ ADB 已连接
)

REM ---------- 启动 ----------
echo.
echo 🚀 启动视频号场控机器人...
echo    控制面板：http://localhost:8080
echo    关闭此窗口可停止机器人
echo.

call venv\Scripts\activate.bat
python main_gui.py %1

pause
