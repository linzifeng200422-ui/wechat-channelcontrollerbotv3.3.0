"""
main_gui.py — Web GUI 控制面板入口

双击运行或命令行执行：python3 main_gui.py [端口号]
自动打开浏览器 http://localhost:8080
"""
import sys
import os
from pathlib import Path

# ===== Windows SSL 证书修复 =====
# Windows 上 Python 默认不使用系统证书库，导致 HTTPS 请求报
# SSL: CERTIFICATE_VERIFY_FAILED。用 certifi 的 CA 证书覆盖。
try:
  import certifi
  os.environ.setdefault('SSL_CERT_FILE', certifi.where())
  os.environ.setdefault('REQUESTS_CA_BUNDLE', certifi.where())
except ImportError:
  pass  # certifi 未安装时跳过（pip 安装依赖时会自动装上）

# 确保当前目录在 path 中
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# iOS 依赖（wda、pyaudio）在系统 Python，需要把 venv 的包加入 path
venv_site = Path(__file__).parent / "venv" / "lib" / "python3.14" / "site-packages"
if venv_site.exists():
    sys.path.insert(0, str(venv_site))

from web.app import start_web

if __name__ == '__main__':
  port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
  start_web(port=port, open_browser=True)
