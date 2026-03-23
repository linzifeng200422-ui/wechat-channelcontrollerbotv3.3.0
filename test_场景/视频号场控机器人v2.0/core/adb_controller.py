"""
adb_controller.py — 纯 ADB + UIA2 HTTP 控制器

- ADB：截图、触屏点击、按键
- UIA2 HTTP API：仅用于中文输入（set_clipboard + PASTE keyevent）
  通过 am instrument 直接启动 UIA2 server，无需 Node.js/Appium

依赖：仅需 adb + requests，零额外服务
APK 自动安装：首次运行时检测设备是否已装 UIA2 server，未装则自动从 apk/ 目录安装
"""
import base64
import io
import os
import subprocess
import threading
import time
from pathlib import Path

import requests
from PIL import Image

from config.settings import config
from utils.logger import setup_logger

logger = setup_logger(__name__)

# UIA2 server 端口（设备端 6790，转发到本地）
_UIA2_LOCAL_PORT = 16790
_UIA2_DEVICE_PORT = 6790
_UIA2_BASE_URL = f"http://127.0.0.1:{_UIA2_LOCAL_PORT}/wd/hub"
_UIA2_INSTRUMENT = (
  "io.appium.uiautomator2.server.test"
  "/androidx.test.runner.AndroidJUnitRunner"
)
# APK 文件路径（相对于项目根目录）
_APK_DIR = Path(__file__).parent.parent / "apk"
_REQUIRED_PACKAGES = [
  ("io.appium.uiautomator2.server", "uia2-server.apk"),
  ("io.appium.uiautomator2.server.test", "uia2-server-test.apk"),
  ("io.appium.settings", "appium-settings.apk"),
]


class ADBController:
  """纯 ADB + UIA2 HTTP 控制器，无需 Appium/Node.js"""

  def __init__(self):
    self.device = config.ADB_DEVICE
    self._adb_prefix = ["adb", "-s", self.device]
    self._uia2_session_id = None
    self._uia2_proc = None  # am instrument 后台进程

    if not self.is_alive():
      logger.error("ADB 设备 %s 不可达，请检查 MuMu 和 adb connect", self.device)
      raise ConnectionError(f"ADB 设备 {self.device} 不可达")
    logger.info("ADB 连接成功: %s", self.device)

    # 首次运行检查并安装 UIA2 APK
    self._ensure_apk_installed()

  # ==================== ADB 基础方法 ====================

  def _run(self, args, timeout=10):
    """执行 ADB 命令，返回 stdout bytes"""
    cmd = self._adb_prefix + args
    try:
      result = subprocess.run(cmd, capture_output=True, timeout=timeout)
      return result.stdout
    except subprocess.TimeoutExpired:
      logger.warning("ADB 命令超时: %s", " ".join(args[:3]))
      return b""
    except Exception as e:
      logger.error("ADB 命令异常: %s", e)
      return b""

  def _run_text(self, args, timeout=10):
    """执行 ADB 命令，返回 stdout 文本"""
    return self._run(args, timeout).decode("utf-8", errors="replace").strip()

  def is_alive(self) -> bool:
    """检测 ADB 设备是否连接"""
    out = self._run_text(["get-state"], timeout=5)
    return out == "device"

  def screenshot(self) -> Image.Image:
    """通过 ADB 截图，返回 PIL Image（内存中）"""
    png_data = self._run(["exec-out", "screencap", "-p"], timeout=10)
    if not png_data or len(png_data) < 100:
      logger.warning("截图数据异常，大小: %d bytes", len(png_data))
      return None
    try:
      return Image.open(io.BytesIO(png_data))
    except Exception as e:
      logger.error("截图解析失败: %s", e)
      return None

  def tap(self, x: int, y: int):
    """触屏点击"""
    self._run(["shell", "input", "tap", str(x), str(y)])

  def press_enter(self):
    """按回车键"""
    self._run(["shell", "input", "keyevent", "66"])

  def press_back(self):
    """按返回键"""
    self._run(["shell", "input", "keyevent", "4"])

  # ==================== APK 自动安装 ====================

  def _ensure_apk_installed(self):
    """
    检查 UIA2 server APK 是否已安装，未安装则自动安装

    新用户首次使用时会自动安装，后续启动跳过
    """
    installed = self._run_text(["shell", "pm", "list", "packages"])
    missing = []
    for pkg, apk_file in _REQUIRED_PACKAGES:
      if f"package:{pkg}" not in installed:
        missing.append((pkg, apk_file))

    if not missing:
      return

    logger.info("首次运行，正在安装必要组件（共 %d 个）...", len(missing))
    for pkg, apk_file in missing:
      apk_path = _APK_DIR / apk_file
      if not apk_path.exists():
        logger.error("APK 文件缺失: %s", apk_path)
        continue
      logger.info("安装 %s ...", pkg)
      result = self._run_text(
        ["install", "-r", "-g", str(apk_path)], timeout=60
      )
      if "Success" in result:
        logger.info("✅ %s 安装成功", pkg)
      else:
        logger.error("❌ %s 安装失败: %s", pkg, result[:100])

  # ==================== UIA2 HTTP 剪贴板输入 ====================

  def _ensure_uia2_server(self):
    """
    确保 UIA2 server 在设备上运行

    通过 am instrument 启动（和 Appium 一样的机制，但不需要 Node.js）
    UIA2 server 运行在 Instrumentation 上下文中，有剪贴板权限
    """
    # 检查是否已有 session
    if self._uia2_session_id:
      try:
        resp = requests.get(
          f"{_UIA2_BASE_URL}/session/{self._uia2_session_id}",
          timeout=3
        )
        if resp.status_code == 200:
          return True
      except Exception:
        self._uia2_session_id = None

    logger.info("启动 UIA2 server（剪贴板通道）...")

    # 1. 后台启动 am instrument
    cmd = self._adb_prefix + [
      "shell", "am", "instrument", "-w",
      "-e", "disableAnalytics", "true",
      _UIA2_INSTRUMENT
    ]
    self._uia2_proc = subprocess.Popen(
      cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    time.sleep(2)

    # 2. 端口转发
    self._run(["forward", f"tcp:{_UIA2_LOCAL_PORT}", f"tcp:{_UIA2_DEVICE_PORT}"])

    # 3. 创建 session
    try:
      resp = requests.post(
        f"{_UIA2_BASE_URL}/session",
        json={"capabilities": {"firstMatch": [{"platformName": "android"}]}},
        timeout=10
      )
      data = resp.json()
      self._uia2_session_id = data.get("sessionId")
      logger.info("UIA2 剪贴板通道就绪 (session=%s)", self._uia2_session_id)
      return True
    except Exception as e:
      logger.error("UIA2 session 创建失败: %s", e)
      return False

  def input_text(self, text: str) -> bool:
    """
    输入中文文本，返回是否成功

    方案：UIA2 HTTP set_clipboard → 验证剪贴板 → ADB keyevent PASTE
    """
    if not self._ensure_uia2_server():
      logger.error("无法输入文本：UIA2 server 不可用")
      return False

    try:
      # base64 编码（UIA2 set_clipboard 协议要求）
      b64_text = base64.b64encode(text.encode("utf-8")).decode("ascii")
      resp = requests.post(
        f"{_UIA2_BASE_URL}/session/{self._uia2_session_id}"
        "/appium/device/set_clipboard",
        json={"contentType": "plaintext", "content": b64_text},
        timeout=5
      )
      if resp.status_code != 200:
        logger.error("set_clipboard HTTP %d: %s", resp.status_code, resp.text[:100])
        return False

      # 验证剪贴板内容是否写入成功
      clip = self.get_clipboard()
      if clip and clip != text:
        logger.warning("剪贴板验证不一致: 期望='%s' 实际='%s'", text[:20], clip[:20])
        # 不算致命，继续尝试粘贴

      time.sleep(0.3)
      # KEYCODE_PASTE = 279
      self._run(["shell", "input", "keyevent", "279"])
      logger.debug("已粘贴: %s", text[:20])
      return True

    except Exception as e:
      logger.error("文本输入失败: %s", e)
      self._uia2_session_id = None  # 下次重连
      return False

  def get_clipboard(self) -> str:
    """通过 UIA2 HTTP API 读取设备剪贴板内容"""
    if not self._uia2_session_id:
      return ""
    try:
      resp = requests.post(
        f"{_UIA2_BASE_URL}/session/{self._uia2_session_id}"
        "/appium/device/get_clipboard",
        json={"contentType": "plaintext"},
        timeout=3
      )
      if resp.status_code == 200:
        data = resp.json()
        content = data.get("value", "")
        if content:
          return base64.b64decode(content).decode("utf-8", errors="replace")
    except Exception as e:
      logger.debug("读取剪贴板失败: %s", e)
    return ""

  # ==================== UIA2 元素查找（动态定位按钮） ====================

  def find_element(self, text: str) -> str | None:
    """
    通过文本查找 UI 元素，返回 elementId

    使用 UiAutomator2 的 UiSelector，按文本精确匹配
    适配任意分辨率，无需硬编码坐标
    """
    if not self._ensure_uia2_server():
      return None
    try:
      # UIA2 W3C WebDriver 兼容 API
      resp = requests.post(
        f"{_UIA2_BASE_URL}/session/{self._uia2_session_id}/element",
        json={
          "using": "android uiautomator",
          "value": f'new UiSelector().text("{text}")'
        },
        timeout=5
      )
      if resp.status_code == 200:
        data = resp.json()
        # W3C 格式返回 {"value": {"ELEMENT": "xxx"}} 或 {"value": {"element-xxx": "xxx"}}
        value = data.get("value", {})
        if isinstance(value, dict):
          # 兼容不同 UIA2 版本的返回格式
          element_id = (
            value.get("ELEMENT")
            or value.get("element-6066-11e4-a52e-4f735466cecf")
          )
          if element_id:
            logger.debug("找到元素 '%s': %s", text, element_id)
            return element_id
      logger.debug("未找到元素 '%s': HTTP %d", text, resp.status_code)
    except Exception as e:
      logger.debug("查找元素 '%s' 失败: %s", text, e)
    return None

  def click_element(self, element_id: str) -> bool:
    """点击指定元素"""
    if not self._uia2_session_id or not element_id:
      return False
    try:
      resp = requests.post(
        f"{_UIA2_BASE_URL}/session/{self._uia2_session_id}"
        f"/element/{element_id}/click",
        json={},
        timeout=5
      )
      return resp.status_code == 200
    except Exception as e:
      logger.debug("点击元素失败: %s", e)
      return False

  def find_and_click(self, text: str) -> bool:
    """
    按文本查找 UI 元素并点击

    适配任意分辨率，无需硬编码坐标
    返回 True 表示找到并点击成功
    """
    element_id = self.find_element(text)
    if not element_id:
      logger.debug("find_and_click: 未找到 '%s'", text)
      return False
    if self.click_element(element_id):
      logger.debug("find_and_click: 已点击 '%s'", text)
      return True
    return False

  def get_current_activity(self) -> str:
    """获取当前 Activity 名称"""
    out = self._run_text(["shell", "dumpsys", "window", "displays"])
    for line in out.split("\n"):
      if "mCurrentFocus" in line or "mFocusedApp" in line:
        return line.strip()
    return ""

  def cleanup(self):
    """清理 UIA2 server 进程"""
    if self._uia2_proc:
      try:
        self._uia2_proc.terminate()
      except Exception:
        pass
      self._uia2_proc = None
    self._uia2_session_id = None


if __name__ == '__main__':
  ctrl = ADBController()
  print(f"设备状态: alive={ctrl.is_alive()}")
  print(f"当前焦点: {ctrl.get_current_activity()}")

  # 截图测试
  img = ctrl.screenshot()
  if img:
    print(f"截图大小: {img.size}")
    img.save("/tmp/adb_screenshot_test.png")
    print("截图已保存到 /tmp/adb_screenshot_test.png")
