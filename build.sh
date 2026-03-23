#!/usr/bin/env zsh
set -euo pipefail

# ==============================
# 视频号场控机器人 — 创建发行包
# 输出：dist/视频号场控机器人v2.0.zip
# ==============================

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

VERSION="v2.0"
PKG_NAME="视频号场控机器人${VERSION}"
DIST_DIR="${SCRIPT_DIR}/dist"
TEMP_DIR="/tmp/${PKG_NAME}"

echo "📦 创建发行包 ${PKG_NAME}..."

# 清理旧的
rm -rf "$TEMP_DIR" "${DIST_DIR}/${PKG_NAME}.zip"
mkdir -p "$TEMP_DIR" "$DIST_DIR"

# 复制项目文件（排除不需要的）
rsync -a \
  --exclude='venv/' \
  --exclude='build/' \
  --exclude='dist/' \
  --exclude='__pycache__/' \
  --exclude='*.pyc' \
  --exclude='.git/' \
  --exclude='.env' \
  --exclude='*.spec' \
  --exclude='test_*.py' \
  --exclude='probe_*.py' \
  --exclude='locate_*.py' \
  "$SCRIPT_DIR/" "$TEMP_DIR/"

# 确保脚本有执行权限
chmod +x "$TEMP_DIR/setup.sh" "$TEMP_DIR/start.sh"
chmod +x "$TEMP_DIR/build.sh" 2>/dev/null || true

# 打 zip
cd /tmp
zip -rq "${DIST_DIR}/${PKG_NAME}.zip" "${PKG_NAME}/"

# 清理临时目录
rm -rf "$TEMP_DIR"

SIZE=$(du -sh "${DIST_DIR}/${PKG_NAME}.zip" | awk '{print $1}')

echo ""
echo "✅ 发行包已创建："
echo "   📁 ${DIST_DIR}/${PKG_NAME}.zip (${SIZE})"
echo ""
echo "📋 分发给他人后的使用流程："
echo "   1. 解压 ${PKG_NAME}.zip"
echo "   2. cd ${PKG_NAME}"
echo "   3. chmod +x setup.sh start.sh"
echo "   4. ./setup.sh   — 自动安装所有依赖"
echo "   5. 编辑 .env    — 填写 API Key 和微信昵称"
echo "   6. ./start.sh   — 启动机器人"
