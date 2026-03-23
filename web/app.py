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

if getattr(sys, 'frozen', False):
    # PyInstaller EXE 环境
    template_folder = os.path.join(sys._MEIPASS, 'web', 'templates')
    static_folder = os.path.join(sys._MEIPASS, 'web', 'static')
    app = Flask(__name__, template_folder=template_folder, static_folder=static_folder)
else:
    # 源码运行环境
    app = Flask(__name__)

app.config['SECRET_KEY'] = 'wxchannel-bot-secret'
socketio = SocketIO(app, cors_allowed_origins="*")

# ==================== 全局状态 ====================
_app_config = AppConfig.from_env()
_bot_thread = None
_bot_running = False
_bot_start_time = 0  # 启动时间戳，计算运行时长
_adb = None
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
  def emit(self, record):
    try:
      msg = self.format(record)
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
             'core.sales_strategy', '__main__']:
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

      uptime = int(time.time() - _bot_start_time) if _bot_running and _bot_start_time else 0

      socketio.emit('heartbeat', {
        'running': _bot_running,
        'adb_alive': adb_alive,
        'uptime': uptime,
        'time': time.strftime('%H:%M:%S'),
        'strategies': _strategy_switches.copy()
      })

      # 物理真机：ADB 掉线时发送专门事件并自动保护
      if _bot_running and not adb_alive and _adb and getattr(_adb, 'is_physical_device', False):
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
      elif _bot_running and not adb_alive:
        socketio.emit('adb_lost', {
          'time': time.strftime('%H:%M:%S'),
          'msg': 'ADB 连接已断开，请检查模拟器状态'
        })
        
      # 物理真机自动恢复检测
      if not _bot_running and _waiting_for_reconnect and _reconnect_target_device:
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
  socketio.emit('status', {'running': _bot_running})
  if _bot_running and _sales_strategy:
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
    'running': _bot_running,  # 关键：告知前端当前是否在运行
  }

  # ADB 自动检测
  try:
    all_devices = ADBController.get_all_online_devices()
    device = ADBController.auto_detect_device(preferred_device=_app_config.ADB_DEVICE)
    if device:
      result['adb_device'] = device
      result['adb_ok'] = True
      # 查询设备详细信息（品牌/型号/版本/分辨率/模拟器品牌）
      result['device_info'] = ADBController.get_device_info(device)
    result['adb_devices'] = all_devices
  except Exception:
    pass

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
  }

  for ui_key, env_key in allowed_fields.items():
    if ui_key in data and data[ui_key] is not None:
      val = data[ui_key]
      if env_key in ('REPLY_COOLDOWN', 'GUARANTEED_REPLY_MINS'):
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

  if _bot_running:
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
  global _bot_thread, _bot_running, _adb, _responder, _audio_listener, _sales_strategy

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

  if 'strategies' in data:
    for k, v in data['strategies'].items():
      if k in _strategy_switches:
        _strategy_switches[k] = bool(v)

  _adb = ADBController(config=_app_config)

  # 共享 OCR reader
  import easyocr
  logging.getLogger('__main__').info("初始化 EasyOCR 模型...")
  _ocr_reader = easyocr.Reader(['ch_sim'], gpu=False, verbose=False)
  logging.getLogger('__main__').info("EasyOCR 初始化完成")

  _responder = Responder(app_config=_app_config, adb=_adb, ocr_reader=_ocr_reader)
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

  _sending_in_progress = [False]  # 防止多线程并发生成同样的回复

  def try_send_reply(stage, context_list):
    """后台线程：生成并发送一条弹幕"""
    # 停止后立即放弃发送
    if not _bot_running:
      return
    # 有线程正在发送中，跳过本轮，防止并发生成同样的回复
    if _sending_in_progress[0]:
      return
    _sending_in_progress[0] = True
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
        context = " ".join(context_list)
        reply = _responder.generate_reply(
          username=_app_config.BOT_NICKNAME or "用户",
          message=context,
          sales_stage=stage,
        )

      if not reply or not _bot_running:
        return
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
      _sending_in_progress[0] = False

  def handle_audio(text):
    """ASR 回调：识别到主播说的话"""
    # 停止后不再处理任何 ASR 事件
    if not _bot_running:
      return
    stage = _sales_strategy.get_current_stage()
    # 推送到前端
    socketio.emit('asr', {
      'time': time.strftime('%H:%M:%S'),
      'text': text[:80],
      'stage': stage,
    })

    # 上下文记忆
    if text.strip():
      _recent_sentences.append(text.strip())
      last_audio_time[0] = time.time()
      voice_alert_triggered[0] = False  # 收到声音，解警

    # 更新销售阶段
    _sales_strategy.update_from_asr(text)

    # 冷却检查
    now = time.time()
    cooldown = _STAGE_COOLDOWN_MAP.get(stage, _app_config.REPLY_COOLDOWN)
    if now - last_reply_time[0] >= cooldown:
      last_reply_time[0] = now
      threading.Thread(
        target=try_send_reply,
        args=(stage, list(_recent_sentences)),
        daemon=True
      ).start()

  def run_bot():
    global _bot_running, _bot_start_time
    _bot_running = True
    _bot_start_time = time.time()
    socketio.emit('status', {'running': True})
    try:
      # 真机场景：scrcpy 把手机音频推到 Mac 扬声器 → SCK 从系统音频直采
      # sounddevice 不可用（这台 Mac 无麦克风输入设备）
      scrcpy_proc = None
      if _adb.is_physical_device:
        import subprocess as _sp
        _scrcpy_cmd = [
          "scrcpy", "-s", _adb.device,
          "--no-video",              # 不要视频画面
          "--audio-source=output",   # 抓手机内部音频输出（直播声音）
          "--audio-buffer=50",       # 增加音频缓冲，防止爆音和丢包断流
          # 刚刚移除了与 output 互斥的 audio-dup，防止引擎原地爆炸闪退
          # 不加 --no-playback：声音要在 Mac 扬声器播放，SCK 才能从系统音频层面采集
        ]
        try:
          scrcpy_proc = _sp.Popen(_scrcpy_cmd, stdout=_sp.DEVNULL, stderr=_sp.PIPE)
          global _scrcpy_proc
          _scrcpy_proc = scrcpy_proc
          logging.getLogger('__main__').info("scrcpy 音频转发已启动 (PID=%d) → 手机音频将通过 Mac 系统音频路由", scrcpy_proc.pid)
          import time as _t
          _t.sleep(2)  # 等 scrcpy server 在手机端启动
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

      # 启动时保存主播头像区域基准截图（灰度），用于 SSIM 换房检测
      _room_ref_gray = None
      try:
        import numpy as _np
        from skimage.metrics import structural_similarity as _ssim_func
        import cv2 as _cv2
        _ref_img = _adb.screenshot()
        if _ref_img is not None:
          _ref_arr = _np.array(_ref_img)
          _h, _w = _ref_arr.shape[:2]
          # 只取主播头像/昵称区域（y:5%~15%, x:0~50%），避开弹幕和特效
          _ref_crop = _ref_arr[int(_h * 0.05):int(_h * 0.15), :int(_w * 0.5), :]
          _room_ref_gray = _cv2.cvtColor(_ref_crop, _cv2.COLOR_RGB2GRAY).copy()
          logging.getLogger('__main__').info("🎯 已保存主播头像区域基准截图 (%dx%d 灰度)，用于 SSIM 换房检测", _room_ref_gray.shape[1], _room_ref_gray.shape[0])
      except Exception as _e:
        logging.getLogger('__main__').warning("基准截图保存失败: %s", _e)

      # start_listening 内部会阻塞，我们同时使用它的外层守护循环抛出无语音时的强制兜底弹幕
      while _bot_running:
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

        # ===== 退出直播间自动停止（SSIM 版） =====
        # 三重检测机制：OCR 底部关键词 + SSIM 主播头像区域比对 + Activity 二次验证
        # SSIM（结构相似性指数）比简单像素差异率更鲁棒，不会因为弹幕/特效/光照变化误判
        if not hasattr(run_bot, '_exit_check_time'):
          run_bot._exit_check_time = now
          run_bot._exit_miss_count = 0
        if now - run_bot._exit_check_time >= 30 and _adb:
          run_bot._exit_check_time = now
          try:
            _exit_img = _adb.screenshot()
            if _exit_img is not None:
              import numpy as _np
              import cv2 as _cv2
              _arr = _np.array(_exit_img)
              _h, _w = _arr.shape[:2]

              # --- 第一层：底部 OCR 检测（优先级最高）---
              _crop = _arr[int(_h * 0.75):, :, :]
              _reader = _responder._ensure_ocr()
              _results = _reader.readtext(_crop)
              _texts = [t[1].strip() for t in _results if t[2] > 0.3]
              _all_text = ' '.join(_texts)
              _live_keywords = ['聊一聊', '说点什么', '参与讨论', '写评论', '礼物', '分享']
              _bottom_ok = any(kw in _all_text for kw in _live_keywords)

              if _bottom_ok:
                # 底部特征词存在 = 确定还在直播间，无论顶部如何变化都重置
                run_bot._exit_miss_count = 0
                # 滑动更新基准图：以 10% 权重混入当前截图，适应光照渐变
                if _room_ref_gray is not None:
                  _cur_crop = _arr[int(_h * 0.05):int(_h * 0.15), :int(_w * 0.5), :]
                  _cur_gray = _cv2.cvtColor(_cur_crop, _cv2.COLOR_RGB2GRAY)
                  _room_ref_gray = (_room_ref_gray.astype(float) * 0.9 + _cur_gray.astype(float) * 0.1).astype(_np.uint8)
              else:
                # --- 第二层：SSIM 主播头像区域比对 ---
                _top_changed = False
                _ssim_score = 1.0
                if _room_ref_gray is not None:
                  try:
                    from skimage.metrics import structural_similarity as _ssim_func
                    _cur_crop = _arr[int(_h * 0.05):int(_h * 0.15), :int(_w * 0.5), :]
                    _cur_gray = _cv2.cvtColor(_cur_crop, _cv2.COLOR_RGB2GRAY)
                    # 确保尺寸一致（防止分辨率变化）
                    if _cur_gray.shape != _room_ref_gray.shape:
                      _cur_gray = _cv2.resize(_cur_gray, (_room_ref_gray.shape[1], _room_ref_gray.shape[0]))
                    _ssim_score = _ssim_func(_room_ref_gray, _cur_gray)
                    if _ssim_score < 0.5:
                      # SSIM < 0.5 = 结构性巨变，主播头像/昵称完全不同了
                      _top_changed = True
                      logging.getLogger('__main__').warning(
                        "⚠️ 主播头像区域 SSIM=%.3f（< 0.5），疑似换了直播间", _ssim_score)
                    else:
                      logging.getLogger('__main__').debug(
                        "主播头像区域 SSIM=%.3f（正常）", _ssim_score)
                  except Exception as _ssim_e:
                    logging.getLogger('__main__').debug("SSIM 计算异常: %s", _ssim_e)

                # --- 第三层：Activity 二次验证 ---
                _activity_in_live = False
                try:
                  import subprocess as _sp_exit
                  _act_result = _sp_exit.run(
                    ['adb', '-s', _adb.device, 'shell',
                     'dumpsys', 'activity', 'activities'],
                    capture_output=True, text=True, timeout=3
                  )
                  _live_activity_keywords = ['FinderLive', 'FinderFeed', 'finder.feed']
                  if any(kw in _act_result.stdout for kw in _live_activity_keywords):
                    _activity_in_live = True
                except Exception:
                  pass

                if _activity_in_live and not _top_changed:
                  # Activity 仍在直播间 + SSIM 正常 = 只是弹幕暂时隐藏
                  run_bot._exit_miss_count += 0.5
                  logging.getLogger('__main__').info(
                    "ℹ️ OCR 未检测到底部关键词，但 Activity 仍在直播间（弹幕可能暂时隐藏），降权计分 %.1f/3",
                    run_bot._exit_miss_count
                  )
                else:
                  run_bot._exit_miss_count += 1
                  _reason = f'换了直播间 (SSIM={_ssim_score:.3f})' if _top_changed else '未检测到直播间特征且 Activity 已离开'
                  logging.getLogger('__main__').warning(
                    "⚠️ %s（连续第 %d 次）", _reason, int(run_bot._exit_miss_count))

              # 连续 3 次异常才触发停止（30s×3=90s 容忍窗口）
              # Activity 降权时需 6 轮（3 分钟）才触发
              if run_bot._exit_miss_count >= 3:
                _stop_reason = '换了直播间' if run_bot._exit_miss_count >= 3 else '未检测到直播间特征'
                logging.getLogger('__main__').error(
                  "🚪 检测到已退出直播间（%s），自动停止机器人！", _stop_reason)
                socketio.emit('room_changed', {
                  'time': time.strftime('%H:%M:%S'),
                  'msg': f'🚪 检测到{_stop_reason}，机器人已自动停止'
                })
                socketio.emit('log', {
                  'time': time.strftime('%H:%M:%S'),
                  'type': 'error',
                  'msg': f'🚪 检测到{_stop_reason}，机器人已自动停止'
                })
                _bot_running = False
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
  global _bot_running, _audio_listener, _bot_start_time, _scrcpy_proc
  _bot_running = False
  _bot_start_time = 0
  if _audio_listener:
    try:
      _audio_listener.stop_listening()
    except Exception:
      pass
  # 停止 scrcpy 音频转发
  if _scrcpy_proc:
    try:
      _scrcpy_proc.terminate()
      _scrcpy_proc = None
      logging.getLogger('__main__').info("scrcpy 音频转发进程已停止")
    except Exception:
      pass
  socketio.emit('status', {'running': False})


def start_web(port=8080, open_browser=True):
  """启动 Web 控制面板"""
  if open_browser:
    threading.Timer(1.5, lambda: webbrowser.open(f'http://localhost:{port}')).start()
  socketio.run(app, host='0.0.0.0', port=port, debug=False, allow_unsafe_werkzeug=True)


if __name__ == '__main__':
  start_web()
