#!/bin/zsh
set -euo pipefail

# ============================================================
# 视频号场控机器人 — 一键启动脚本
# 用法：./start.sh [端口号，默认 8080]
# ============================================================

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

PORT="${1:-8080}"

# ---------- 前置检查 ----------
if [ ! -d "venv" ]; then
  echo "❌ 未找到 venv，请先运行 ./setup.sh 安装"
  exit 1
fi

if [ ! -f ".env" ]; then
  echo "❌ 未找到 .env 配置文件，请先运行 ./setup.sh"
  exit 1
fi

# 检查必填配置
source .env 2>/dev/null || true
if [ -z "${BOT_NICKNAME:-}" ]; then
  echo "⚠️  BOT_NICKNAME 未配置！请编辑 .env 填写你的微信昵称"
  echo "   否则机器人会回复自己的弹幕导致死循环"
  echo ""
fi
if [ -z "${LLM_API_KEY:-}" ] || [ "${LLM_API_KEY}" = "your_api_key_here" ]; then
  echo "⚠️  LLM_API_KEY 未配置！机器人将使用内置规则引擎回复"
  echo "   如需 AI 智能回复，请在 .env 中填写 API Key"
  echo ""
fi

# ---------- 检查 ADB 连接 ----------
ADB_DEVICE="${ADB_DEVICE:-127.0.0.1:16384}"
echo "🔌 连接 ADB 设备 $ADB_DEVICE ..."
adb connect "$ADB_DEVICE" 2>/dev/null || true
if adb -s "$ADB_DEVICE" get-state 2>/dev/null | grep -q "device"; then
  echo "   ✅ ADB 已连接"
else
  echo "   ⚠️  ADB 未连接，请确保 MuMu 模拟器已启动"
  echo "   机器人启动后可通过 Web 面板重试连接"
fi

# ---------- 启动 ----------
echo ""
echo "🚀 启动视频号场控机器人..."
echo "   控制面板：http://localhost:$PORT"
echo "   按 Ctrl+C 停止"
echo ""

# macOS OpenMP 兼容修复（防止多运行时冲突导致卡死）
export OMP_NUM_THREADS=1
export KMP_DUPLICATE_LIB_OK=TRUE

# iOS 需要使用系统 Python（/opt/homebrew/bin/python3）才能加载 wda、pyaudio 等依赖
/opt/homebrew/bin/python3 main_gui.py
