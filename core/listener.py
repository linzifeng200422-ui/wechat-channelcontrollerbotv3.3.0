"""
listener.py — 基于 ADB 截图 + EasyOCR 的微信视频号直播弹幕提取

核心流程（参考 GitHub LittleSource/wechat-live-barrage-tool）：
  1. ADB exec-out screencap → PIL Image
  2. 裁剪弹幕区域（屏幕左下方）
  3. EasyOCR 识别中文文本
  5. 去重后回调
"""
import logging
import time
import re
from collections import OrderedDict
import numpy as np
from PIL import ImageFile

ImageFile.LOAD_TRUNCATED_IMAGES = True

from config.settings import AppConfig
from core.adb_controller import ADBController
from core.ocr_service import OCRService
from utils.logger import setup_logger

logger = setup_logger(__name__)

# 需要忽略的系统消息关键词（不是真实用户弹幕）
SYSTEM_KEYWORDS = ["下单了", "关注了主播", "来了", "送出了", "正在去购买",
                   "正在购买", "号商品", "关注了"]

# 指数退避参数
_BASE_RETRY_INTERVAL = 3
_MAX_RETRY_INTERVAL = 15
_RECONNECT_THRESHOLD = 5


def _is_user_comment(text: str) -> bool:
  """判断是否是真实用户评论（排除系统消息）"""
  for kw in SYSTEM_KEYWORDS:
    if kw in text:
      return False
  return True


def _parse_comment(text: str) -> tuple:
  """
  解析弹幕文本，提取用户名和消息内容

  微信视频号弹幕格式：
    - 用户弹幕：  "昵称：内容"（全角冒号）或 "昵称:内容"（半角冒号）
    - 主播回复：  "主播昵称 回复 用户：内容"
    - 系统消息：  "昵称 下单了1号商品" / "昵称 来了" 等

  OCR 可能把全角冒号识别成半角，统一处理
  """
  text = text.strip()

  # 主播回复格式
  m = re.match(r'^主播.+?\s+回复\s+(.+?)[：:](.+)$', text)
  if m:
    return "主播", m.group(2).strip()

  # 普通用户弹幕（全角或半角冒号）
  for sep in ["：", ":"]:
    if sep in text:
      parts = text.split(sep, 1)
      username = parts[0].strip()
      message = parts[1].strip()
      # 用户名过滤：太长或为空的不是有效弹幕
      if username and message and len(username) <= 20:
        return username, message

  return None, None


class DanmuListener:
  """基于 ADB 截图 + EasyOCR 的直播弹幕提取"""

  def __init__(self, app_config: AppConfig = None, adb=None, ocr_reader=None, on_status=None):
    if app_config is None:
        app_config = AppConfig.from_env()
    self.config = app_config
    self.is_running = False
    self.adb = adb
    self._on_status = on_status  # 可选回调: on_status(msg: str)
    # 用 OrderedDict 记录已处理过的弹幕文本（保持插入顺序，截断时移除最早的）
    self._seen_texts = OrderedDict()
    self._consecutive_failures = 0
    self._dynamic_danmu_region = None  # 由 _detect_danmu_region() 计算
    # bot 自身昵称，每次处理前动态读取
    if self.config.BOT_NICKNAME:
      logger.info("已配置 Bot 昵称过滤: '%s'", self.config.BOT_NICKNAME)
    else:
      logger.warning("未配置 BOT_NICKNAME，可能产生自回复死循环！")

    # 全局 OCR 服务（scan_region 等全部走这个单例）
    self._ocr_service = OCRService.get_instance()
    # 允许外部注入 reader（兼容旧接口），否则从全局服务懒加载
    if ocr_reader:
      self._reader = ocr_reader
      logger.info("使用外部注入的 OCR 实例")
    else:
      self._reader = self._ocr_service.get_reader()
      logger.info("获取全局共享 OCR 服务完成")

  def _report(self, msg):
    """内部辅助：同时输出 logger 和 on_status 回调"""
    logger.info(msg)
    if self._on_status:
      try:
        self._on_status(msg)
      except Exception:
        pass

  def _detect_danmu_region(self):
    """
    30 秒内循环重试探测弹幕区域坐标

    通过 OCR 扫描屏幕下半部，查找"聊一聊"等关键词按钮，
    反向推算弹幕安全区域。每 3 秒重试一次，最多 10 次。
    探测成功写入 self._dynamic_danmu_region；
    30 秒全部失败则抛出 RuntimeError。
    """
    max_attempts = 10
    retry_interval = 3  # 每 3 秒重试一次，共 30 秒
    keywords = ["聊一聊", "说点什么", "参与讨论", "写评论"]

    for attempt in range(max_attempts):
      elapsed = attempt * retry_interval
      self._report(f"🔍 弹幕坐标探测中... (第{elapsed}秒/30秒，第{attempt + 1}次尝试)")

      # 1. 尝试截图
      try:
        img = self.adb.screenshot()
      except Exception as e:
        reason = f"截图异常: {str(e)[:60]}"
        self._report(f"❌ 探测失败 - {reason}")
        if attempt < max_attempts - 1:
          time.sleep(retry_interval)
        continue

      if img is None:
        self._report("❌ 探测失败 - ADB 截图返回空（设备可能未连接）")
        if attempt < max_attempts - 1:
          time.sleep(retry_interval)
        continue

      # 2. 调用全局 OCR 服务只扫描屏幕下半部（y_start_ratio=0.5）
      try:
        results = self._ocr_service.scan_region(img, y_start_ratio=0.5, conf_threshold=0.3)
      except Exception as e:
        reason = f"OCR 引擎异常: {str(e)[:60]}"
        self._report(f"❌ 探测失败 - {reason}")
        if attempt < max_attempts - 1:
          time.sleep(retry_interval)
        continue

      if not results:
        self._report("❌ 探测失败 - OCR 未识别到任何文字（屏幕可能全黑或加载中）")
        if attempt < max_attempts - 1:
          time.sleep(retry_interval)
        continue

      # 3. 搜索关键词按钮
      btn_y = None
      for (text, conf, cx, cy, bbox) in results:
        if any(kw in text for kw in keywords):
          btn_y = cy
          # scan_region 已经是绝对坐标，直接取图高宽推算
          h, w = img.height, img.width
          break

      if btn_y:
        # 反向推算弹幕安全区域
        y2 = btn_y - int(h * 0.02)
        y1 = max(0, btn_y - int(h * 0.40))
        x1 = 0
        x2 = int(w * 0.70)
        self._dynamic_danmu_region = (x1, y1, x2, y2)
        self._report(
          f"✅ 弹幕坐标探测成功！(第{elapsed}秒) 基于按钮(y={btn_y})获得区域: {self._dynamic_danmu_region}"
        )
        return

      # 列出 OCR 扫到的文字帮助排查
      ocr_texts = [f"{t[0]}({t[1]:.1f})" for t in results[:5]]
      self._report(
        f"❌ 探测失败 - 未找到弹幕输入框关键词{keywords}，"
        f"OCR 识别到: {', '.join(ocr_texts)}..."
      )
      if attempt < max_attempts - 1:
        time.sleep(retry_interval)

    # 30 秒全部失败
    error_msg = (
      "⛔ 30秒内未检测到直播间弹幕区域！"
      "请确认：1) 设备已进入直播间 2) 屏幕底部可见「聊一聊」输入框 3) ADB 连接正常"
    )
    self._report(error_msg)
    raise RuntimeError(error_msg)

  def _scan_danmu(self):
    """
    截图 → 裁剪 → OCR → 解析弹幕

    返回 OCR 识别出的原始文本列表 ["昵称：消息", ...]
    失败返回 None
    """
    try:
      # 1. ADB 截图
      img = self.adb.screenshot()
      if img is None:
        raise RuntimeError("截图失败")

      # 2. 使用已探测的弹幕区域裁剪
      x1, y1, x2, y2 = self._dynamic_danmu_region
      crop = img.crop((x1, y1, x2, y2))

      # 3. OCR 识别（通过 OCR 单例的 readtext_safe 走并发锁保护）
      img_array = np.array(crop)
      results = self._ocr_service.readtext_safe(img_array)

      # 4. 提取文本
      comments = []
      for (bbox, text, confidence) in results:
        if confidence < 0.3:  # 置信度过低跳过
          continue
        text = text.strip()
        if text:
          comments.append(text)

      # 成功时重置失败计数
      self._consecutive_failures = 0
      return comments

    except Exception as e:
      self._consecutive_failures += 1
      backoff = min(
        _BASE_RETRY_INTERVAL * (2 ** (self._consecutive_failures - 1)),
        _MAX_RETRY_INTERVAL
      )
      logger.warning(
        "扫描弹幕失败 (连续 %d 次, 等待 %.0fs): %s",
        self._consecutive_failures, backoff, str(e)[:80]
      )
      time.sleep(backoff)
      return None

  def start_listening(self, callback):
    """
    开始监听弹幕

    callback 签名: callback(username: str, message: str)
    """
    # 启动前先探测弹幕区域坐标（30 秒重试，失败抛异常）
    if self._dynamic_danmu_region is None:
      self._detect_danmu_region()
    logger.info("开始监听直播间弹幕(OCR模式)...")
    self.is_running = True

    try:
      while self.is_running:
        texts = self._scan_danmu()
        if texts is None:
          continue

        for text in texts:
          if not text or text in self._seen_texts:
            continue

          self._seen_texts[text] = True

          # 只处理真实用户评论，忽略系统消息
          if not _is_user_comment(text):
            logger.debug("跳过系统消息: %s", text[:30])
            continue

          username, message = _parse_comment(text)
          if username and message:
            # 过滤 bot 自身发送的弹幕
            bot_nick = self.config.BOT_NICKNAME
            if bot_nick and username == bot_nick:
              logger.debug("跳过自身弹幕: %s", message[:30])
              continue
            logger.info("弹幕 [%s]: %s", username, message)
            callback(username, message)

        # 防止 seen_texts 无限增长（保留最近 200 条，与 Watchdog 一致）
        if len(self._seen_texts) > 300:
          # OrderedDict 有序，popitem(last=False) 移除最早的
          while len(self._seen_texts) > 200:
            self._seen_texts.popitem(last=False)

        # OCR 扫描间隔（1 秒平衡响应速度与 CPU 负载）
        time.sleep(1.0)

    except KeyboardInterrupt:
      self.stop_listening()
    except Exception as e:
      logger.error("监听致命异常: %s", e)
      self.stop_listening()

  def stop_listening(self):
    """停止监听"""
    logger.info("停止弹幕监听")
    self.is_running = False


if __name__ == '__main__':
  from core.adb_controller import ADBController

  cfg = AppConfig.from_env()
  adb = ADBController(config=cfg)
  logger.info("独立测试模式 — ADB 设备: %s", adb.device)

  def test_cb(u, m):
    logger.info("Test >> [%s]: %s", u, m)

  lst = DanmuListener(app_config=cfg, adb=adb)
  try:
    lst.start_listening(test_cb)
  except KeyboardInterrupt:
    lst.stop_listening()
  except RuntimeError as e:
    logger.error("启动失败: %s", e)
