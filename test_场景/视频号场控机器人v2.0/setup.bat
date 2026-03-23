@echo off
chcp 65001 >nul
title 视频号场控机器人 - 安装向导

echo.
echo 🤖 视频号场控机器人 — 安装向导
echo ================================
echo.

REM ---------- 1. 检查 Python ----------
echo 🔍 检查 Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ 未找到 python，请先安装 Python 3.10+
    echo    下载: https://www.python.org/downloads/
    echo    安装时勾选 "Add Python to PATH"
    pause
    exit /b 1
)
for /f "tokens=2" %%i in ('python --version 2^>^&1') do echo    ✅ Python %%i

REM ---------- 2. 检查 ADB ----------
echo 🔍 检查 ADB...
adb version >nul 2>&1
if errorlevel 1 (
    echo ⚠️  未找到 adb，请手动安装：
    echo    1. 下载: https://developer.android.com/studio/releases/platform-tools
    echo    2. 解压后将 platform-tools 目录添加到系统 PATH
    echo.
    echo    安装完成后重新运行本脚本
    pause
    exit /b 1
)
echo    ✅ ADB 已安装

REM ---------- 3. 创建虚拟环境 ----------
echo 📦 创建 Python 虚拟环境...
if not exist "venv" (
    python -m venv venv
    echo    ✅ venv 已创建
) else (
    echo    已存在，跳过
)

REM ---------- 4. 安装依赖 ----------
echo 📦 安装 Python 依赖...
call venv\Scripts\activate.bat
pip install --upgrade pip -q
pip install -r requirements.txt -q
echo    ✅ 依赖安装完成

REM ---------- 5. 生成 .env ----------
if not exist ".env" (
    echo 📝 生成配置文件...
    copy .env.example .env >nul
    echo.
    echo ⚠️  请编辑 .env 文件，填写以下必填项：
    echo    1. LLM_API_KEY   — 你的 AI 模型 API 密钥
    echo    2. BOT_NICKNAME  — 你的微信昵称（防自回复死循环）
    echo.
    echo    编辑命令：notepad .env
) else (
    echo 📝 .env 已存在，跳过
)

echo.
echo ================================
echo ✅ 安装完成！
echo.
echo 📋 下一步：
echo    1. 编辑 .env 填写 API Key 和微信昵称
echo    2. 打开 MuMu 模拟器，确保微信已登录
echo    3. 双击 start.bat 启动机器人
echo ================================
echo.
pause
