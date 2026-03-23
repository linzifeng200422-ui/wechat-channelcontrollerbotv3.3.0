"""
web/app.py — Flask Web GUI 控制面板

提供：截图预览、弹幕区域框选、配置编辑、一键启停、实时日志
"""
import base64
import io
import json
import logging
import os
import sys
import threading
import time
import webbrowser

from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO

# 确保可以 import 项目模块
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import config, Config
from core.adb_controller import ADBController
from core.listener import DanmuListener
from core.responder import Responder

app = Flask(__name__)
app.config['SECRET_KEY'] = 'wxchannel-bot-secret'
socketio = SocketIO(app, cors_allowed_origins="*")

# 全局状态
_bot_thread = None
_bot_running = False
_adb = None
_listener = None
_responder = None


# ==================== WebSocket 日志 Handler ====================

class SocketIOLogHandler(logging.Handler):
  """将日志推送到前端 WebSocket"""
  def emit(self, record):
    try:
      msg = self.format(record)
      socketio.emit('log', {
        'time': time.strftime('%H:%M:%S'),
        'level': record.levelname,
        'msg': msg
      })
    except Exception:
      pass


# 给所有 core.* logger 挂上 SocketIO handler
_ws_handler = SocketIOLogHandler()
_ws_handler.setFormatter(logging.Formatter('%(name)s - %(message)s'))
for name in ['core.adb_controller', 'core.listener', 'core.responder', '__main__']:
  logging.getLogger(name).addHandler(_ws_handler)


# ==================== 页面路由 ====================

@app.route('/')
def index():
  return render_template('index.html')


# ==================== API ====================

@app.route('/api/status')
def api_status():
  """获取机器人运行状态"""
  global _adb
  adb_ok = False
  if _adb:
    try:
      adb_ok = _adb.is_alive()
    except Exception:
      pass
  return jsonify({
    'running': _bot_running,
    'adb_connected': adb_ok,
    'config': {
      'adb_device': config.ADB_DEVICE,
      'llm_api_base': config.LLM_API_BASE,
      'llm_model': config.LLM_MODEL,
      'bot_nickname': config.BOT_NICKNAME,
      'reply_cooldown': config.REPLY_COOLDOWN,
      'danmu_region': config.DANMU_REGION,
      'chat_btn_pos': config.CHAT_BTN_POS,
      'send_btn_pos': config.SEND_BTN_POS,
    }
  })


@app.route('/api/screenshot')
def api_screenshot():
  """获取 ADB 截图（base64 PNG）"""
  global _adb
  try:
    if not _adb:
      _adb = ADBController()
    img = _adb.screenshot()
    if img is None:
      return jsonify({'error': '截图失败'}), 500
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    b64 = base64.b64encode(buf.getvalue()).decode('ascii')
    return jsonify({
      'image': b64,
      'width': img.size[0],
      'height': img.size[1]
    })
  except Exception as e:
    return jsonify({'error': str(e)}), 500


@app.route('/api/config', methods=['POST'])
def api_save_config():
  """保存配置到 .env 文件"""
  data = request.json
  env_path = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env'
  )

  # 读取现有 .env
  lines = []
  if os.path.exists(env_path):
    with open(env_path, 'r', encoding='utf-8') as f:
      lines = f.readlines()

  # 要更新的键值
  updates = {}
  field_map = {
    'adb_device': 'ADB_DEVICE',
    'llm_api_key': 'LLM_API_KEY',
    'llm_api_base': 'LLM_API_BASE',
    'llm_model': 'LLM_MODEL',
    'bot_nickname': 'BOT_NICKNAME',
    'reply_cooldown': 'REPLY_COOLDOWN',
    'danmu_region': 'DANMU_REGION',
    'chat_btn_pos': 'CHAT_BTN_POS',
    'send_btn_pos': 'SEND_BTN_POS',
  }

  for ui_key, env_key in field_map.items():
    if ui_key in data and data[ui_key]:
      updates[env_key] = str(data[ui_key])

  # 更新已有行或追加
  new_lines = []
  updated_keys = set()
  for line in lines:
    key = line.split('=', 1)[0].strip()
    if key in updates:
      new_lines.append(f"{key}={updates[key]}\n")
      updated_keys.add(key)
    else:
      new_lines.append(line)

  # 追加新键
  for key, val in updates.items():
    if key not in updated_keys:
      new_lines.append(f"{key}={val}\n")

  with open(env_path, 'w', encoding='utf-8') as f:
    f.writelines(new_lines)

  # 重新加载配置
  from dotenv import load_dotenv
  load_dotenv(env_path, override=True)

  return jsonify({'ok': True})


@app.route('/api/start', methods=['POST'])
def api_start():
  """启动机器人"""
  global _bot_thread, _bot_running, _adb, _listener, _responder

  if _bot_running:
    return jsonify({'error': '已在运行中'}), 400

  try:
    _adb = ADBController()

    # 共享 OCR reader（避免 listener 和 responder 各加载一次模型）
    import easyocr
    logging.getLogger('__main__').info("初始化 EasyOCR 模型...")
    _ocr_reader = easyocr.Reader(['ch_sim'], gpu=False, verbose=False)
    logging.getLogger('__main__').info("EasyOCR 初始化完成")

    _responder = Responder(adb=_adb, ocr_reader=_ocr_reader)
    _listener = DanmuListener(adb=_adb, ocr_reader=_ocr_reader)

    def handle_danmu(username, message):
      try:
        # 推送到前端
        socketio.emit('danmu', {
          'time': time.strftime('%H:%M:%S'),
          'user': username,
          'msg': message
        })
        reply = _responder.generate_reply(username, message)
        if reply:
          socketio.emit('reply', {
            'time': time.strftime('%H:%M:%S'),
            'reply': reply
          })
          _responder.send_reply(reply)
      except Exception as e:
        logging.getLogger('__main__').error("处理弹幕异常: %s", e)

    def run_bot():
      global _bot_running
      _bot_running = True
      socketio.emit('status', {'running': True})
      try:
        _listener.start_listening(callback=handle_danmu)
      except Exception as e:
        logging.getLogger('__main__').error("机器人异常退出: %s", e)
      finally:
        _bot_running = False
        socketio.emit('status', {'running': False})

    _bot_thread = threading.Thread(target=run_bot, daemon=True)
    _bot_thread.start()

    return jsonify({'ok': True})
  except Exception as e:
    return jsonify({'error': str(e)}), 500


@app.route('/api/stop', methods=['POST'])
def api_stop():
  """停止机器人"""
  global _bot_running, _listener
  if _listener:
    _listener.stop_listening()
  _bot_running = False
  return jsonify({'ok': True})


def start_web(port=8080, open_browser=True):
  """启动 Web 控制面板"""
  if open_browser:
    threading.Timer(1.5, lambda: webbrowser.open(f'http://localhost:{port}')).start()
  socketio.run(app, host='0.0.0.0', port=port, debug=False, allow_unsafe_werkzeug=True)


if __name__ == '__main__':
  start_web()
