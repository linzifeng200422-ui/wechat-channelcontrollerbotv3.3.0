@echo off
chcp 65001 >nul 2>nul
title 视频号场控机器人 v2.2.9

REM =============================================
REM  视频号场控机器人 v2.2.9 — 一键安装并启动
REM  双击此文件即可完成全部安装和启动
REM =============================================

set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"

REM ---------- ADB 环境 ----------
set "PATH=%SCRIPT_DIR%platform-tools;%PATH%"

REM ========== 判断是首次安装还是直接启动 ==========
if exist "venv\Scripts\python.exe" goto :START

REM =============================================
REM  首次安装流程
REM =============================================
echo.
echo ============================================
echo   视频号场控机器人 v2.2.9 — 首次安装
echo   全自动安装，请耐心等待...
echo ============================================
echo.

REM --- 检查 Python ---
echo [1/5] 检查 Python 环境...
python --version >nul 2>&1
if errorlevel 1 (
    echo.
    echo  ╔══════════════════════════════════════╗
    echo  ║  未检测到 Python！请先安装：         ║
    echo  ║  https://www.python.org/downloads/   ║
    echo  ║                                      ║
    echo  ║  安装时务必勾选：                    ║
    echo  ║  [√] Add Python to PATH              ║
    echo  ╚══════════════════════════════════════╝
    echo.
    pause
    exit /b 1
)
for /f "tokens=2" %%i in ('python --version 2^>^&1') do echo   OK: Python %%i

REM --- 检查 ADB ---
echo [2/5] 检查 ADB...
if exist "%SCRIPT_DIR%platform-tools\adb.exe" (
    echo   OK: 使用内置 ADB
) else (
    adb version >nul 2>&1
    if errorlevel 1 (
        echo   [警告] 未找到 ADB，模拟器连接可能失败
    ) else (
        echo   OK: ADB 已就绪
    )
)

REM --- 创建虚拟环境 ---
echo [3/5] 创建 Python 虚拟环境...
python -m venv venv
if errorlevel 1 (
    echo   [错误] 虚拟环境创建失败！
    pause
    exit /b 1
)
echo   OK: 虚拟环境已创建

REM --- 安装依赖 ---
echo.
echo [4/5] 安装依赖包（首次需下载，请等待）...
echo ============================================
echo.
venv\Scripts\pip.exe install --upgrade pip >nul 2>&1
if exist "%SCRIPT_DIR%wheels" (
    echo   [离线模式] 从本地 wheels 安装...
    venv\Scripts\pip.exe install --no-index --find-links "%SCRIPT_DIR%wheels" -r requirements_win.txt
) else (
    echo   [在线模式] 从网络下载...
    venv\Scripts\pip.exe install -r requirements_win.txt --extra-index-url https://download.pytorch.org/whl/cpu --progress-bar on
)
echo.

REM --- 尝试安装可选依赖 soundcard（WASAPI 引擎） ---
echo   [可选] 安装 WASAPI 音频引擎...
venv\Scripts\pip.exe install soundcard >nul 2>&1
if errorlevel 1 (
    echo   跳过 soundcard（不影响核心功能）
) else (
    echo   OK: soundcard 已安装
)

REM --- .env 配置 ---
echo [5/5] 检查配置文件...
if not exist ".env" (
    if exist ".env.example" (
        copy .env.example .env >nul
        echo   已从模板创建 .env 配置文件
    ) else if exist ".env.enc" (
        echo   OK: 使用加密配置 .env.enc
    ) else (
        echo   [警告] 未找到配置文件模板
    )
) else (
    echo   OK: .env 配置已存在
)

echo.
echo ============================================
echo   安装完成！运行环境自检...
echo ============================================
echo.
venv\Scripts\python.exe self_check.py

REM =============================================
:START
REM  启动流程（每次双击直接到这里）
REM =============================================

REM --- 连接 ADB ---
for /f "tokens=1,* delims==" %%a in ('findstr /b "ADB_DEVICE" .env 2^>nul') do set "ADB_DEVICE=%%b"
if "%ADB_DEVICE%"=="" set "ADB_DEVICE=127.0.0.1:16384"

REM 自动判断：含冒号=模拟器IP:PORT，不含=真机序列号
echo %ADB_DEVICE% | findstr ":" >nul 2>&1
if errorlevel 1 (
    echo [ADB] 检测到真机: %ADB_DEVICE%
    adb -s %ADB_DEVICE% get-state >nul 2>&1
) else (
    echo [ADB] 连接模拟器: %ADB_DEVICE%
    adb connect %ADB_DEVICE% >nul 2>&1
    adb -s %ADB_DEVICE% get-state >nul 2>&1
)
if errorlevel 1 (
    echo [提示] ADB 未连接，请确保手机已插入/模拟器已启动
    echo        真机用户请参阅「真机使用指南.md」
) else (
    echo [OK] ADB 已连接
)

REM --- 启动 ---
echo.
echo ============================================
echo   视频号场控机器人 v2.2.9 启动中...
echo   浏览器将自动打开控制面板
echo   关闭此窗口即停止运行
echo ============================================
echo.

venv\Scripts\python.exe main_gui.py

pause
