#!/bin/zsh
set -euo pipefail

# ============================================================
# 视频号场控机器人 — 一键安装脚本
# 用法：chmod +x setup.sh && ./setup.sh
# ============================================================

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "🤖 视频号场控机器人 — 安装向导"
echo "================================"
echo ""

# ---------- 1. 检查 Python ----------
echo "🔍 检查 Python..."
if ! command -v python3 &>/dev/null; then
  echo "❌ 未找到 python3，请先安装 Python 3.10+"
  echo "   brew install python3"
  exit 1
fi
PY_VER=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
echo "   ✅ Python $PY_VER"

# ---------- 2. 检查 ADB ----------
echo "🔍 检查 ADB..."
if ! command -v adb &>/dev/null; then
  echo "⚠️  未找到 adb，正在通过 brew 安装..."
  if command -v brew &>/dev/null; then
    brew install --cask android-platform-tools
  else
    echo "❌ 也未找到 brew，请手动安装 ADB："
    echo "   https://developer.android.com/studio/releases/platform-tools"
    exit 1
  fi
fi
echo "   ✅ ADB $(adb version | head -1)"

# ---------- 3. 编译 SystemAudioDump（ScreenCaptureKit 音频采集）----------
echo "🔧 编译 SystemAudioDump（音频采集工具）..."
SCK_DIR="$SCRIPT_DIR/tools/systemAudioDump"
SCK_BIN="$SCK_DIR/bin/SystemAudioDump"
if [ ! -f "$SCK_BIN" ]; then
  if ! command -v swiftc &>/dev/null; then
    echo "❌ 未找到 swiftc，请先安装 Xcode Command Line Tools:"
    echo "   xcode-select --install"
    exit 1
  fi
  SRCFILE="$SCK_DIR/Sources/SystemAudioDump/main.swift"
  mkdir -p "$SCK_DIR/bin_universal" "$SCK_DIR/bin"
  echo "   编译 arm64..."
  swiftc -O -parse-as-library -target arm64-apple-macosx15.0 \
    -framework ScreenCaptureKit -framework AVFoundation \
    -framework CoreMedia -framework CoreVideo \
    -o "$SCK_DIR/bin_universal/SystemAudioDump_arm64" "$SRCFILE"
  echo "   编译 x86_64..."
  swiftc -O -parse-as-library -target x86_64-apple-macosx15.0 \
    -framework ScreenCaptureKit -framework AVFoundation \
    -framework CoreMedia -framework CoreVideo \
    -o "$SCK_DIR/bin_universal/SystemAudioDump_x86_64" "$SRCFILE"
  echo "   合并 Universal Binary..."
  lipo -create \
    "$SCK_DIR/bin_universal/SystemAudioDump_arm64" \
    "$SCK_DIR/bin_universal/SystemAudioDump_x86_64" \
    -output "$SCK_BIN"
  chmod +x "$SCK_BIN"
  echo "   ✅ SystemAudioDump 编译完成 (Universal Binary)"
else
  echo "   ✅ SystemAudioDump 已存在，跳过编译"
fi


# ---------- 4. 创建虚拟环境 ----------
echo "📦 创建 Python 虚拟环境..."
if [ -d "venv" ]; then
  echo "   ⚠️ 检测到历史残留 venv，正在将其彻底抹除重建..."
  rm -rf venv
fi
python3 -m venv venv
echo "   ✅ 纯净版 venv 已重生"

# ---------- 5. 安装依赖  ----------
echo "📦 安装 Python 依赖..."
source venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt -q
echo "   ✅ 依赖安装完成"

# ---------- 6. 生成 .env ----------
if [ ! -f ".env" ]; then
  echo "📝 生成配置文件..."
  cp .env.example .env
  echo ""
  echo "⚠️  请编辑 .env 文件，填写以下必填项："
  echo "   1. LLM_API_KEY   — 你的 AI 模型 API 密钥"
  echo "   2. BOT_NICKNAME  — 你的微信昵称（防自回复死循环）"
  echo ""
  echo "   编辑命令：nano .env 或 open .env"
else
  echo "📝 .env 已存在，跳过"
fi

echo ""
echo "================================"
echo "✅ 安装完成！"
echo ""
echo "📋 下一步："
echo "   1. 编辑 .env 填写 API Key 和微信昵称"
echo "   2. 打开 MuMu 模拟器，确保微信已登录"
echo "   3. 运行 ./start.sh 启动机器人"
echo "================================"
