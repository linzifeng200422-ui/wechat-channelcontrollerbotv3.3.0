"""
web/app.py — Flask Web GUI 控制面板 v2.0

提供：
- 设备自动检测（ADB / 系统 / 音频）
- 直播间配置（人设 / 商品 / 冷却）
- 7 个拟人化策略开关
- 实时日志 WebSocket 推送
- 一键启停
"""
import base64
import io
import logging
import os
import platform
import sys
import threading
import time
import webbrowser
from collections import deque

from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO

# 确保可以 import 项目模块
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import AppConfig
from core.adb_controller import ADBController
from core.responder import Responder, _STAGE_COOLDOWN_MAP
from core.audio_listener import AudioListener
from core.sales_strategy import SalesStrategy
from core.ocr_service import OCRService

if getattr(sys, 'frozen', False):
    # PyInstaller EXE 环境
    template_folder = os.path.join(sys._MEIPASS, 'web', 'templates')
    static_folder = os.path.join(sys._MEIPASS, 'web', 'static')
    app = Flask(__name__, template_folder=template_folder, static_folder=static_folder)
else:
    # 源码运行环境
    app = Flask(__name__)

app.config['SECRET_KEY'] = 'wxchannel-bot-secret'
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

# ==================== 全局状态 ====================
_app_config = AppConfig.from_env()
_bot_thread = None
_bot_running = threading.Event()  # v3.0.0: 用 Event 替代裸布尔，解决多线程可见性问题
_bot_start_time = 0  # 启动时间戳，计算运行时长
_adb = None
_device = None
_responder = None
_audio_listener = None
_scrcpy_proc = None  # scrcpy 音频转发进程（真机场景）
_sales_strategy = None

# 断线自动重连全局状态（仅真机有效）
_waiting_for_reconnect = False
_bot_start_kwargs = {}
_reconnect_target_device = ""

# 策略开关：读取环境变量中的配置（若有），提供给前端，用户可以 toggle
_strategy_switches = {
  "cmd_echo": os.getenv("ST_CMD_ECHO", "true").lower() == "true",
  "jitter_delay": os.getenv("ST_JITTER_DELAY", "true").lower() == "true",
  "silence_skip": os.getenv("ST_SILENCE_SKIP", "true").lower() == "true",
  "dedup_memory": os.getenv("ST_DEDUP_MEMORY", "true").lower() == "true",
  "emotion_follow": os.getenv("ST_EMOTION_FOLLOW", "true").lower() == "true",
  "typo_humanize": os.getenv("ST_TYPO_HUMANIZE", "true").lower() == "true",
  "screen_aware": os.getenv("ST_SCREEN_AWARE", "true").lower() == "true",
}

# 上下文记忆缓冲区（策略6，与 test_5 中一致）
_recent_sentences = deque(maxlen=5)


# ==================== WebSocket 日志 Handler ====================

class SocketIOLogHandler(logging.Handler):
  """将日志推送到前端 WebSocket，并根据内容附加类型标签"""
  # 需要隐藏的技术名词（只藏名称，不藏操作）
  _HIDE_KEYWORDS = [
    # ASR 技术名
    'FunASR', 'funasr', 'paraformer', 'DashScope', 'dashscope',
    # ADB 工具名
    'scrcpy', 'uiautomator', 'uia2', 'UIA2',
    # OCR 引擎名
    'EasyOCR', 'easyocr',
    # 音频引擎名
    'sounddevice', 'soundcard', 'WASAPI', 'ScreenCaptureKit',
  ]

  def emit(self, record):
    try:
      msg = self.format(record)
      # 隐藏技术细节日志（ERROR 除外，错误信息仍需展示）
      if record.levelname != 'ERROR':
        for _kw in self._HIDE_KEYWORDS:
          if _kw in msg:
            return  # 静默跳过，不推送到前端
      # 自动标记日志类型供前端着色
      log_type = "info"
      if "发送弹幕" in msg or "弹幕发送成功" in msg:
        log_type = "send"
      elif "沉默跳过" in msg:
        log_type = "silence"
      elif "拦截极度相似" in msg:
        log_type = "dedup"
      elif "命中指令直通" in msg:
        log_type = "cmd"
      elif "失败" in msg or "ERROR" in record.levelname:
        log_type = "error"
      elif "收到" in msg and "主播" in msg:
        log_type = "asr"

      socketio.emit('log', {
        'time': time.strftime('%H:%M:%S'),
        'level': record.levelname,
        'type': log_type,
        'msg': msg
      })
    except Exception:
      pass


# 给所有 core.* logger 挂上 SocketIO handler + 确保 StreamHandler（终端输出）和 INFO 级别
_ws_handler = SocketIOLogHandler()
_ws_handler.setFormatter(logging.Formatter('%(message)s'))
_log_fmt = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
for name in ['core.adb_controller', 'core.responder', 'core.audio_listener',
             'core.sales_strategy', 'core.listener', '__main__']:
  _logger = logging.getLogger(name)
  _logger.addHandler(_ws_handler)
  # 确保有 StreamHandler（终端/文件输出），避免日志只推 WebSocket 而终端看不到
  if not any(isinstance(h, logging.StreamHandler) and not isinstance(h, SocketIOLogHandler) for h in _logger.handlers):
    _sh = logging.StreamHandler()
    _sh.setFormatter(_log_fmt)
    _logger.addHandler(_sh)
  _logger.setLevel(logging.INFO)


# ==================== 心跳 + ADB 存活检测线程 ====================

def _heartbeat_loop():
  """每 5 秒向前端推送心跳，包含运行状态、ADB 存活、运行时长"""
  while True:
    time.sleep(5)
    try:
      adb_alive = False
      if _adb:
        try:
          adb_alive = _adb.is_alive()
        except Exception:
          pass

      uptime = int(time.time() - _bot_start_time) if _bot_running.is_set() and _bot_start_time else 0

      socketio.emit('heartbeat', {
        'running': _bot_running.is_set(),
        'adb_alive': adb_alive,
        'uptime': uptime,
        'time': time.strftime('%H:%M:%S'),
        'strategies': _strategy_switches.copy(),
      })

      # 物理真机：ADB 掉线时发送专门事件并自动保护
      if _bot_running.is_set() and not adb_alive and _adb and getattr(_adb, 'is_physical_device', False):
        global _waiting_for_reconnect, _reconnect_target_device
        logging.getLogger('__main__').warning("物理设备断开连接，进入自动挂起保护模式...")
        _reconnect_target_device = _adb.device
        _waiting_for_reconnect = True
        _api_stop_internal()
        socketio.emit('adb_lost', {
          'time': time.strftime('%H:%M:%S'),
          'msg': '物理设备数据线已断开，进入自动挂机保护中...'
        })
      # 模拟器：ADB 掉线时仅警告
      elif _bot_running.is_set() and not adb_alive:
        socketio.emit('adb_lost', {
          'time': time.strftime('%H:%M:%S'),
          'msg': 'ADB 连接已断开，请检查模拟器状态'
        })
        
      # 物理真机自动恢复检测
      if not _bot_running.is_set() and _waiting_for_reconnect and _reconnect_target_device:
        try:
          import subprocess
          out = subprocess.check_output(['adb', 'devices'], timeout=3).decode()
          if _reconnect_target_device in out and 'device' in out.split(_reconnect_target_device)[1].split('\n')[0]:
            logging.getLogger('__main__').info("🚀 检测到物理设备重新连接，正在自动恢复运行...")
            _waiting_for_reconnect = False
            _api_start_internal(_bot_start_kwargs)
        except Exception:
          pass
    except Exception:
      pass

_heartbeat_thread = threading.Thread(target=_heartbeat_loop, daemon=True, name="Heartbeat")
_heartbeat_thread.start()


# ==================== 页面路由 ====================

@app.route('/')
def index():
  return render_template('index.html')


# WebSocket 连接时立即推送当前状态（解决页面刷新后状态丢失）
@socketio.on('connect')
def handle_ws_connect():
  socketio.emit('status', {'running': _bot_running.is_set()})
  if _bot_running.is_set() and _sales_strategy:
    try:
      socketio.emit('stage', {
        'time': time.strftime('%H:%M:%S'),
        'stage': _sales_strategy.get_current_stage()
      })
    except Exception:
      pass


# ==================== 自动检测 API ====================

@app.route('/api/detect', methods=['GET'])
def api_detect():
  """一次性自动检测所有环境信息"""
  result = {
    'os': platform.system(),
    'os_display': 'macOS' if platform.system() == 'Darwin' else 'Windows',
    'adb_device': None,
    'adb_ok': False,
    'audio_engine': 'sck' if platform.system() == 'Darwin' else 'wasapi',
    'bot_nickname': _app_config.BOT_NICKNAME or '',
    'bot_persona': _app_config.BOT_PERSONA or '',
    'product_info': _app_config.PRODUCT_INFO or '',
    'reply_cooldown': _app_config.REPLY_COOLDOWN,
    'guaranteed_reply_mins': _app_config.GUARANTEED_REPLY_MINS,
    'strategies': _strategy_switches.copy(),
    # v3.0.0: 人设选择（0=随机，1=羊毛党，2=细节控，3=捧场老粉，4=犹豫纠结型）
    'persona_index': int(getattr(_app_config, 'PERSONA_INDEX', 0) or 0),
    'persona_options': [
      {'value': 0, 'label': '🎲 随机（每轮直播随机一个）'},
      {'value': 1, 'label': '🐑 羊毛党/跟风小白（容易被煽动，一听限量就着急）'},
      {'value': 2, 'label': '🔍 细节控/挑剔精（谨慎爱挑刺，总怀疑主播忽悠）'},
      {'value': 3, 'label': '🎉 捧场老粉/气氛组（活泼外向，喜欢活跃气氛）'},
      {'value': 4, 'label': '😰 犹豫纠结型（想买又怕踩坑，喜欢问大家意见）'},
    ],
    'running': _bot_running.is_set(),  # 关键：告知前端当前是否在运行
  }

  # ADB 自动检测
  try:
    all_devices = ADBController.get_all_online_devices()
    device = ADBController.auto_detect_device(preferred_device=_app_config.ADB_DEVICE)
    if device:
      result['adb_device'] = device
      result['adb_ok'] = True
      result['device_info'] = ADBController.get_device_info(device)
    result['adb_devices'] = all_devices
  except Exception:
    pass

  # iOS 自动检测（WDA + 音频设备）
  try:
    from core.device_factory import DeviceController
    devices = DeviceController.enumerate_devices()
    result['ios_devices'] = devices.get('ios', [])
    if devices['ios']:
      result['ios_detected'] = True
      result['ios_ip'] = devices['ios'][0]['ip']
      result['ios_audio_ready'] = devices['ios'][0].get('audio_ready', False)
    else:
      result['ios_detected'] = False
  except Exception:
    result['ios_detected'] = False
    result['ios_devices'] = []

  return jsonify(result)


@app.route('/api/screenshot')
def api_screenshot():
  """获取 ADB 截图（base64 PNG）"""
  global _adb
  try:
    if not _adb:
      _adb = ADBController(config=_app_config)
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


# ==================== 配置保存 API ====================

def _update_env_file(key, value):
  """辅助函数：将配置持久化写入 .env 文件"""
  env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env')
  try:
    lines = []
    if os.path.exists(env_path):
      with open(env_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
        
    key_prefix = f"{key}="
    found = False
    for i, line in enumerate(lines):
      if line.strip().startswith(key_prefix):
        # 如果原来的值没引号，且新值有各种特殊字符，用单引号包裹比较安全
        lines[i] = f"{key}='{value}'\n"
        found = True
        break
        
    if not found:
      lines.append(f"{key}='{value}'\n")
      
    with open(env_path, 'w', encoding='utf-8') as f:
      f.writelines(lines)
  except Exception as e:
    logging.getLogger('__main__').error("写入 .env 失败: %s", e)

@app.route('/api/config', methods=['POST'])
def api_save_config():
  """保存用户可配置项（隐藏 LLM/ASR 密钥）并持久化到 .env"""
  data = request.json

  # 只允许用户修改这些字段（LLM_API_KEY 等不暴露）
  allowed_fields = {
    'bot_nickname': 'BOT_NICKNAME',
    'bot_persona': 'BOT_PERSONA',
    'product_info': 'PRODUCT_INFO',
    'reply_cooldown': 'REPLY_COOLDOWN',
    'guaranteed_reply_mins': 'GUARANTEED_REPLY_MINS',
    'adb_device': 'ADB_DEVICE',
    'persona_index': 'PERSONA_INDEX',  # v3.0.0: 人设选择
  }

  for ui_key, env_key in allowed_fields.items():
    if ui_key in data and data[ui_key] is not None:
      val = data[ui_key]
      if env_key in ('REPLY_COOLDOWN', 'GUARANTEED_REPLY_MINS', 'PERSONA_INDEX'):
        val = int(val)
      # 1. 内存更新
      setattr(_app_config, env_key, val)
      # 2. 持久化到磁盘（转回字符串）
      _update_env_file(env_key, str(val).replace("'", "\\'"))

  # 保存策略开关
  if 'strategies' in data:
    for k, v in data['strategies'].items():
      if k in _strategy_switches:
        _strategy_switches[k] = bool(v)
        env_key = f"ST_{k.upper()}"
        _update_env_file(env_key, "true" if v else "false")

  return jsonify({'ok': True})


# ==================== 启动 / 停止 ====================

@app.route('/api/start', methods=['POST'])
def api_start():
  """启动机器人"""
  global _bot_running, _waiting_for_reconnect, _bot_start_kwargs

  if _bot_running.is_set():
    return jsonify({'error': '已在运行中'}), 400

  _waiting_for_reconnect = False # 用户手动点击启动，清除挂起状态
  data = request.json or {}
  _bot_start_kwargs = data

  try:
    _api_start_internal(data)
    return jsonify({'ok': True})
  except Exception as e:
    import traceback
    logging.getLogger('__main__').error("启动失败: %s", traceback.format_exc())
    return jsonify({'error': str(e)}), 500


def _api_start_internal(data):
  """内部启动机器人逻辑"""
  global _bot_thread, _bot_running, _adb, _device, _responder, _audio_listener, _sales_strategy

  # 每次全新启动时，清空遗留的 ASR 记忆上下文，防止切换直播间后发生语境串台
  _recent_sentences.clear()

  if data.get('bot_nickname'):
    _app_config.BOT_NICKNAME = data['bot_nickname']
  if data.get('bot_persona'):
    _app_config.BOT_PERSONA = data['bot_persona']
  if data.get('product_info'):
    _app_config.PRODUCT_INFO = data['product_info']
  if data.get('reply_cooldown'):
    _app_config.REPLY_COOLDOWN = int(data['reply_cooldown'])
  if data.get('guaranteed_reply_mins') is not None:
    _app_config.GUARANTEED_REPLY_MINS = float(data['guaranteed_reply_mins'])
  
  if data.get('adb_device') and data['adb_device'] != _app_config.ADB_DEVICE:
    _app_config.ADB_DEVICE = data['adb_device']

  # iOS 设备配置
  if data.get('device_type'):
    _app_config.DEVICE_TYPE = data['device_type']
  if data.get('ios_wifi_ip'):
    _app_config.IOS_WIFI_IP = data['ios_wifi_ip']

  if 'strategies' in data:
    for k, v in data['strategies'].items():
      if k in _strategy_switches:
        _strategy_switches[k] = bool(v)

  # 设备初始化：自动检测 iOS/Android
  from core.device_factory import DeviceController
  global _device
  _device = DeviceController(mode="auto", config=_app_config)
  _adb = _device  # 兼容已有代码

  logging.getLogger('__main__').info("📱 设备类型: %s", _device.device_type)

  # ====== 全局共享 OCR 服务 ======
  _ocr_service = OCRService.get_instance()
  if _device.is_ios:
    logging.getLogger('__main__').info("iOS 模式: 跳过 EasyOCR 预热（使用 Vision Framework）")
  else:
    logging.getLogger('__main__').info("预热全局 EasyOCR 模型...")
    _ocr_service.get_reader()

  _responder = Responder(app_config=_app_config, adb=_adb)
  # 将策略开关注入到 responder 实例
  _responder._strategy_switches = _strategy_switches

  _sales_strategy = SalesStrategy(app_config=_app_config, silence_timeout=20)

  last_reply_time = [0.0]
  last_audio_time = [time.time()]
  voice_alert_triggered = [False]

  def handle_stage_change(stage_name):
    socketio.emit('stage', {
      'time': time.strftime('%H:%M:%S'),
      'stage': stage_name
    })

  _sales_strategy.on_stage_change = handle_stage_change

  _sending_in_progress = threading.Event()  # 防止多线程并发生成同样的回复
  _sending_lock = threading.Event()  # 发送期间 set，退出检测会跳过，避免 tap/OCR 竞争

  def try_send_reply(stage, context_list):
    """后台线程：生成并发送一条弹幕"""
    # 停止后立即放弃发送
    if not _bot_running.is_set():
      return
    # 有线程正在发送中，跳过本轮，防止并发生成同样的回复
    if _sending_in_progress.is_set():
      return
    _sending_in_progress.set()
    try:
      if not context_list:
        # ASR 回调可能只是比兜底计时晚了零点几秒，先等 3 秒给 ASR 一个追赶机会
        time.sleep(3)
        context_list = list(_recent_sentences)
      
      if not context_list:
        # 等了 3 秒仍然没有音频数据，走冷场话术
        logging.getLogger('__main__').warning("⚠️ 监听通道当前零音频数据，触发驻场冷场/破冰话术池")
        import random
        cold_pool = [
            "怎么没声音了呀", 
            "蹲一个介绍", 
            "前排听课", 
            "挂着听听", 
            "主播今天状态不错啊",
            "有没有什么福利呀",
            "来了来了",
            "坐等上链接",
            "这个好看呀",
            "想要+1",
        ]
        # 冷场话术也要去重：如果刚发过的就排除掉
        if hasattr(_responder, '_sent_history'):
          _recent_cold = set(list(_responder._sent_history)[-5:])
          _available = [c for c in cold_pool if c not in _recent_cold]
          if _available:
            cold_pool = _available
        reply = random.choice(cold_pool)
        socketio.emit('log', {
          'time': time.strftime('%H:%M:%S'),
          'type': 'warning',
          'msg': f'零音频输入，触发挂机驻场话术: {reply}'
        })
      else:
        # 只取最新一段 ASR 文本给 LLM，不要拼接历史（避免旧内容主导回复）
        latest = str(context_list[-1]) if context_list else ""
        reply = _responder.generate_reply(
          username="主播",  # 必须写主播，千万不能传 BOT_NICKNAME，否则会被 Responder 过滤掉
          message=latest,
          sales_stage=stage,
        )

      if not reply or not _bot_running.is_set():
        return
      _sending_lock.set()  # 上锁：暂停退出检测的 tap/OCR，防止干扰发送流程
      result = _responder.send_reply(reply, sales_stage=stage)
      if result:
        # 发送成功后只保留最新 1 条，防止旧内容主导 LLM 反复生成同款回复
        if len(_recent_sentences) > 1:
          latest = _recent_sentences[-1]
          _recent_sentences.clear()
          _recent_sentences.append(latest)
        socketio.emit('reply_sent', {
          'time': time.strftime('%H:%M:%S'),
          'reply': reply,
          'stage': stage,
        })
    finally:
      _sending_lock.clear()  # 解锁：恢复退出检测
      _sending_in_progress.clear()

  def handle_audio(text):
    """ASR 回调：识别到主播说的话"""
    # 停止后不再处理任何 ASR 事件
    if not _bot_running.is_set():
      return
    stage = _sales_strategy.get_current_stage()
    # 推送到前端
    socketio.emit('asr', {
      'time': time.strftime('%H:%M:%S'),
      'text': text[:80],
      'stage': stage,
    })

    # 上下文记忆
    stripped_text = text.strip() if isinstance(text, str) else str(text)
    if stripped_text:
      _recent_sentences.append(stripped_text)
      last_audio_time[0] = time.time()
      voice_alert_triggered[0] = False  # 收到声音，解警

    # 更新销售阶段
    _sales_strategy.update_from_asr(text)

    # v3.2.0: 每条 ASR 都过 LLM，由模型判断是否回复
    threading.Thread(
      target=try_send_reply,
      args=(stage, [stripped_text] if stripped_text else []),
      daemon=True
    ).start()

  def run_bot():
    global _bot_running, _bot_start_time
    _bot_running.set()
    _bot_start_time = time.time()
    socketio.emit('status', {'running': True})
    try:
      # 真机 Android 场景：scrcpy 把手机音频推到 Mac 扬声器
      # iOS 场景：跳过 scrcpy，用 USB PyAudio 录制
      scrcpy_proc = None
      _is_ios = getattr(_device, 'is_ios', False) if '_device' in globals() and _device is not None else False

      if _is_ios:
        # iOS: 启动 USB 音频录制
        logging.getLogger('__main__').info("🍎 iOS 模式: 启动 USB 音频录制...")
        _device.start_ios_audio(chunk_seconds=5)
        import time as _t
        _t.sleep(1)

        # iOS: 文件监视器 — 用 dashscope SDK 做文件级 ASR
        def _ios_audio_watcher():
          import os as _os
          import glob as _glob
          _ios_dir = "/tmp/ios_audio_chunks"
          _os.makedirs(_ios_dir, exist_ok=True)
          _processed = set()
          logging.getLogger('__main__').info("🎧 iOS 音频监视器启动: %s", _ios_dir)

          # 预热 dashscope ASR
          _asr_ready = False
          try:
            import dashscope
            from dashscope.audio.asr import Transcription as _ASR
            _asr_key = _app_config.ASR_API_KEY or _app_config.LLM_API_KEY
            dashscope.api_key = _asr_key
            _asr_ready = True
            logging.getLogger('__main__').info("🎧 DashScope ASR SDK 就绪")
          except ImportError:
            logging.getLogger('__main__').error("❌ dashscope 未安装: pip install dashscope")
          except Exception as _e:
            logging.getLogger('__main__').error("❌ ASR 初始化失败: %s", _e)

          while _bot_running.is_set():
            try:
              new_files = sorted([f for f in _glob.glob(f"{_ios_dir}/chunk_*.wav") if f not in _processed])
              for wf in new_files[-3:]:  # 只处理最新 3 个，避免积压
                _processed.add(wf)
                _text = None

                if _asr_ready:
                  try:
                    import dashscope
                    from dashscope.audio.asr import Transcription as _ASR
                    # 文件识别 — 将本地文件转为 file:// URL
                    task_response = _ASR.call(
                      model='paraformer-v2',
                      file_urls=[f'file://{wf}'],
                      language_hints=['zh'],
                    )
                    if task_response.status_code == 200:
                      # 轮询结果
                      import time as _t2
                      task_id = task_response.output['task_id']
                      for _ in range(30):  # 最多等 30 秒
                        _t2.sleep(1)
                        result = _ASR.fetch(task_id)
                        if result.status_code == 200 and result.output.get('results'):
                          _text = result.output['results'][0].get('transcription', '').strip()
                          break
                        elif result.output.get('task_status') == 'FAILED':
                          break
                  except Exception as _e:
                    logging.getLogger('__main__').debug("iOS ASR 异常: %s", _e)

                if _text and len(_text) > 1:
                  logging.getLogger('__main__').info("🎧 iOS ASR: %s", _text[:60])
                  handle_audio(_text)

              # 清理旧文件，保留最新 20 个
              all_files = sorted(_glob.glob(f"{_ios_dir}/chunk_*.wav"))
              if len(all_files) > 30:
                for old in all_files[:len(all_files)-20]:
                  try: _os.remove(old)
                  except: pass
                  _processed.discard(old)

            except Exception:
              pass
            time.sleep(5)

        _watcher_thread = threading.Thread(target=_ios_audio_watcher, daemon=True)
        _watcher_thread.start()

        # iOS 主循环
        handle_stage_change(_sales_strategy.get_current_stage())
        while _bot_running.is_set():
          time.sleep(1)
          now = time.time()
          if now - last_audio_time[0] >= 300 and not voice_alert_triggered[0]:
            voice_alert_triggered[0] = True
            logging.getLogger('__main__').warning("⚠️ 5分钟无语音输入，请检查 USB 音频连接")
          if _app_config.GUARANTEED_REPLY_MINS > 0:
            gap = now - last_audio_time[0]
            if gap >= _app_config.GUARANTEED_REPLY_MINS * 60:
              logging.getLogger('__main__').info("兜底弹幕触发 (%.0f秒无语音)", gap)
              handle_audio("（主播继续讲）")
              last_audio_time[0] = now
        return

      elif _adb.is_physical_device:
        import subprocess as _sp
        _scrcpy_cmd = [
          "scrcpy", "-s", _adb.device,
          "--audio-source=output",   # 恢复至 v2.0 的神来之笔：内部 output 路由，手机物理静音，推给 Mac 发声
          "--audio-buffer=50",       # 增加音频缓冲，防止爆音和丢包断流
        ]
        try:
          # 【致命 Bug 修复】：必须将 stdout 和 stderr 都定向到 DEVNULL！
          # 增加 start_new_session=True 将 scrcpy 剥离出当前 Python 进程组，
          # 防止 SystemAudioDump (ScreenCaptureKit) 因同组原因静默过滤掉它的声音。
          scrcpy_proc = _sp.Popen(_scrcpy_cmd, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL, start_new_session=True)
          global _scrcpy_proc
          _scrcpy_proc = scrcpy_proc
          logging.getLogger('__main__').info("scrcpy 音频转发已启动 (RAW 零延迟, PID=%d) → 手机音频将通过 Mac 系统路由", scrcpy_proc.pid)
          import time as _t
          _t.sleep(2)  # 等 scrcpy server 在手机端启动完成，否则 SCK 抓不到声音
        except Exception as e:
          logging.getLogger('__main__').warning("scrcpy 启动失败: %s，ASR 可能无法工作", e)

      logging.getLogger('__main__').info("正在创建 AudioListener (device=%s)...", _adb.device)
      _audio_listener_instance = AudioListener(
        device_serial=_adb.device, app_config=_app_config
      )
      logging.getLogger('__main__').info("AudioListener 创建成功 (引擎=%s, ASR=%s)", 
                                         _audio_listener_instance.engine, _audio_listener_instance.asr_engine)
      # 保存全局引用以便停止
      global _audio_listener
      _audio_listener = _audio_listener_instance

      handle_stage_change(_sales_strategy.get_current_stage())
      _audio_listener_instance.start_listening(callback=handle_audio)

      logging.getLogger('__main__').info("全链路启动完成，正在监听直播声音...")


      # start_listening 内部会阻塞，我们同时使用它的外层守护循环抛出无语音时的强制兜底弹幕
      # start_listening 内部会阻塞，我们同时使用它的外层守护循环抛出无语音时的强制兜底弹幕
      while _bot_running.is_set():
        time.sleep(1)
        now = time.time()
        
        # 【新增：5分钟静音致命警告】
        if now - last_audio_time[0] >= 300 and not voice_alert_triggered[0]:
          voice_alert_triggered[0] = True
          logging.getLogger('__main__').error("🚨 警告：连续 5 分钟没有任何声音输入，存在封号风险！")
          socketio.emit('log', {
            'time': time.strftime('%H:%M:%S'),
            'type': 'error',
            'msg': '🚨 致命风险：已连续 5 分钟未捕获任何声音！纯机器人盲打有极速封号危险，请检查监听设备！'
          })
          # macOS 短促警报声
          if platform.system() == 'Darwin':
            import os
            os.system('afplay /System/Library/Sounds/Ping.aiff &')
        
        mins = _app_config.GUARANTEED_REPLY_MINS
        if mins > 0:
          # 如果配置了兜底时间，且最后一次发弹幕时间超过该时间（或者开播超过该时间都没发），强制发一条
          if last_reply_time[0] == 0.0:
             # 首次：赋予启动基准时间，防止启动立刻爆一条
             last_reply_time[0] = _bot_start_time
          
          if now - last_reply_time[0] >= mins * 60:
             logging.getLogger('__main__').info("👻 触发兜底发送机制（已沉默超过 %d 分钟）", mins)
             last_reply_time[0] = now
             stage_curr = _sales_strategy.get_current_stage()
             threading.Thread(
               target=try_send_reply,
               args=(stage_curr, list(_recent_sentences)),
               daemon=True
             ).start()

        # ===== 退出直播间自动停止 =====
        # 策略：OCR 底部关键词 → 没找到则点击屏幕唤出弹幕 → 再 OCR 一次
        if not hasattr(run_bot, '_exit_check_time'):
          run_bot._exit_check_time = now
          run_bot._exit_miss_count = 0
        if now - run_bot._exit_check_time >= 10 and _adb:
          run_bot._exit_check_time = now
          # 发送进行中时跳过退出检测，避免 tap/OCR 竞争导致互相干扰
          if _sending_lock.is_set():
            continue
          try:
            def _ocr_check_bottom(img):
              _results = _ocr_service.scan_region(img, y_start_ratio=0.75, conf_threshold=0.3)
              _all_text = ' '.join([t[0] for t in _results])
              _live_keywords = ['聊一聊', '说点什么', '参与讨论', '写评论', '礼物', '分享', '购物车']
              return any(kw in _all_text for kw in _live_keywords)

            _exit_img = _adb.screenshot()
            if _exit_img is not None:
              _bottom_ok = _ocr_check_bottom(_exit_img)

              if not _bottom_ok:
                # 第一次没找到，点击屏幕中央唤出弹幕覆盖层
                import numpy as _np
                _arr = _np.array(_exit_img)
                _h, _w = _arr.shape[:2]
                _adb.tap(_w // 2, _h // 2)
                logging.getLogger('__main__').info("退出检测：底部特征未命中，点击屏幕唤醒弹幕后重试...")
                import time as _t
                _t.sleep(2.0)  # 等待 UI 渲染完毕后再 OCR，避免击穿动画过程
                # 重新截图 OCR
                _exit_img2 = _adb.screenshot()
                if _exit_img2 is not None:
                  _bottom_ok = _ocr_check_bottom(_exit_img2)

              if _bottom_ok:
                run_bot._exit_miss_count = 0
              else:
                run_bot._exit_miss_count += 1
                logging.getLogger('__main__').warning(
                  "⚠️ 退出检测：仍未找到特征关键词（连续第 %d 次）", run_bot._exit_miss_count)

              if run_bot._exit_miss_count >= 10:
                logging.getLogger('__main__').error("🚪 检测到连续 10 次无直播间特征（~100秒），自动停止机器人！")
                socketio.emit('room_changed', {
                  'time': time.strftime('%H:%M:%S'),
                  'msg': '🚪 检测到已退出直播间，机器人已自动停止'
                })
                socketio.emit('log', {
                  'time': time.strftime('%H:%M:%S'),
                  'type': 'error',
                  'msg': '🚪 检测到已退出直播间，机器人已自动停止'
                })
                _bot_running.clear()
                break
          except Exception as _e:
            logging.getLogger('__main__').debug("退出检测异常: %s", _e)

    except Exception as e:
      import traceback
      logging.getLogger('__main__').error("机器人异常退出: %s\n%s", e, traceback.format_exc())
      # 异常退出也要及时通知前端
      socketio.emit('log', {
        'time': time.strftime('%H:%M:%S'),
        'type': 'error',
        'msg': f'机器人异常崩溃: {e}'
      })
    finally:
      # 完整清理所有资源（音频线程、scrcpy 进程等），而不是仅设标志位
      _api_stop_internal()
      # 清除函数属性，防止下次启动残留
      for attr in ('_exit_check_time', '_exit_miss_count'):
        if hasattr(run_bot, attr):
          delattr(run_bot, attr)

  _bot_thread = threading.Thread(target=run_bot, daemon=True)
  _bot_thread.start()


@app.route('/api/stop', methods=['POST'])
def api_stop():
  """停止机器人"""
  global _waiting_for_reconnect
  _waiting_for_reconnect = False # 用户主动停止，消除挂起状态
  _api_stop_internal()
  return jsonify({'ok': True})


def _api_stop_internal():
  """内部停止逻辑"""
  global _bot_running, _audio_listener, _bot_start_time, _scrcpy_proc, _device
  _bot_running.clear()
  _bot_start_time = 0

  # 停止音频监听
  if _audio_listener:
    try:
      _audio_listener.stop_listening()
    except Exception:
      pass

  # 停止 iOS 音频录制
  if _device and getattr(_device, 'is_ios', False):
    try:
      _device.stop_ios_audio()
      logging.getLogger('__main__').info("iOS 音频录制已停止")
    except Exception:
      pass

  # 停止 scrcpy 音频转发
  if _scrcpy_proc:
    try:
      _scrcpy_proc.terminate()
      _scrcpy_proc.kill()
      _scrcpy_proc = None
      logging.getLogger('__main__').info("scrcpy 音频转发进程已停止")
    except Exception:
      pass

  import subprocess as _sp
  _sp.run(["pkill", "-f", "scrcpy.*" + (_adb.device if _adb else "")], capture_output=True, timeout=3)
  _sp.run(["pkill", "-f", "SystemAudioDump"], capture_output=True, timeout=3)
  logging.getLogger('__main__').info("已执行底层清理，查杀残留进程")
  socketio.emit('status', {'running': False})


def start_web(port=8080, open_browser=True):
  """启动 Web 控制面板"""
  if open_browser:
    threading.Timer(1.5, lambda: webbrowser.open(f'http://localhost:{port}')).start()
  socketio.run(app, host='0.0.0.0', port=port, debug=False, allow_unsafe_werkzeug=True)


if __name__ == '__main__':
  start_web()
