"""
main_gui.py — Web GUI 控制面板入口

双击运行或命令行执行：python3 main_gui.py [端口号]
自动打开浏览器 http://localhost:8080
"""
import sys
import os

# 确保当前目录在 path 中
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from web.app import start_web

if __name__ == '__main__':
  port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
  start_web(port=port, open_browser=True)
