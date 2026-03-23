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
import random
import subprocess
import threading
import time
from pathlib import Path

import requests
from PIL import Image

from config.settings import AppConfig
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

  @staticmethod
  def _check_usb_android_devices() -> list:
    """通过 macOS ioreg 检测 USB 上是否有 Android 手机（即使 adb 看不到）"""
    usb_androids = []
    try:
      result = subprocess.run(
        ["ioreg", "-p", "IOUSB", "-w", "0"],
        capture_output=True, text=True, timeout=5
      )
      # 匹配 ioreg 设备节点行，格式如：+-o SAMSUNG_Android@03100000
      # 只看节点名称，避免把键盘、鼠标等外设误判为手机
      android_keywords = [
        "android", "samsung_android", "xiaomi_phone", "huawei_phone",
        "pixel", "oneplus", "oppo_phone", "vivo_phone",
      ]
      # 更宽松的品牌匹配（但要求是设备节点名，非外设类名）
      brand_keywords = [
        "samsung", "xiaomi", "huawei", "oppo", "vivo",
        "realme", "oneplus", "redmi", "honor", "meizu",
      ]
      # 外设排除词
      exclude_words = [
        "keyboard", "mouse", "receiver", "hub", "charger",
        "cable", "headset", "earphone", "speaker", "portable",
        "controller", "gamepad", "watch", "band", "tracker",
      ]
      for line in result.stdout.split("\n"):
        # ioreg 设备节点行格式：+-o DeviceName@address <class ...>
        if "+-o " not in line:
          continue
        # 提取设备名
        try:
          node_name = line.split("+-o ")[-1].split("@")[0].strip().lower()
        except Exception:
          continue
        # 排除明确的外设
        if any(ex in node_name for ex in exclude_words):
          continue
        # 检查是否匹配 Android 手机特征
        for kw in android_keywords:
          if kw in node_name:
            usb_androids.append(node_name)
            break
    except Exception:
      pass
    # 去重
    return list(dict.fromkeys(usb_androids))

  @staticmethod
  def _get_all_adb_devices_raw() -> list:
    """获取 adb devices 的原始行（包含 unauthorized/offline 等状态）"""
    raw_devices = []
    try:
      result = subprocess.run(["adb", "devices"], capture_output=True, timeout=5, text=True)
      lines = result.stdout.strip().split('\n')
      for line in lines[1:]:
        parts = line.strip().split()
        if len(parts) >= 2:
          raw_devices.append({"serial": parts[0], "status": parts[1]})
    except Exception as e:
      logger.error("执行 adb devices 出错: %s", e)
    return raw_devices

  @staticmethod
  def auto_detect_device(preferred_device: str = None) -> str:
    """
    智能推断最合适的 ADB 设备地址。
    完整覆盖：模拟器端口嗅探 + USB 物理手机检测 + adb 重启重试 + 授权引导。
    """
    # ── 第1步：先看 adb 当前已有的设备（包括 USB 直连的手机）──
    devices = ADBController.get_all_online_devices()
    if devices:
      return ADBController._pick_best_device(devices, preferred_device)

    # ── 第2步：嗅探常见模拟器端口 ──
    common_ports = ["127.0.0.1:16384", "127.0.0.1:7555", "127.0.0.1:5555",
                    "127.0.0.1:62001", "127.0.0.1:16416"]
    if preferred_device and preferred_device not in common_ports:
      common_ports.insert(0, preferred_device)

    for port in common_ports:
      try:
        subprocess.run(["adb", "connect", port], capture_output=True, timeout=2)
      except Exception:
        pass

    devices = ADBController.get_all_online_devices()
    if devices:
      return ADBController._pick_best_device(devices, preferred_device)

    # ── 第3步：重启 adb server 后再试（解决 daemon 卡死问题）──
    logger.warning("未检测到任何设备，尝试重启 ADB server...")
    try:
      subprocess.run(["adb", "kill-server"], capture_output=True, timeout=5)
      time.sleep(1)
      subprocess.run(["adb", "start-server"], capture_output=True, timeout=10)
      time.sleep(2)
    except Exception as e:
      logger.error("ADB server 重启失败: %s", e)

    # 重启后再嗅探一轮
    for port in common_ports:
      try:
        subprocess.run(["adb", "connect", port], capture_output=True, timeout=2)
      except Exception:
        pass

    devices = ADBController.get_all_online_devices()
    if devices:
      logger.info("ADB server 重启后成功检测到设备")
      return ADBController._pick_best_device(devices, preferred_device)

    # ── 第4步：诊断——检查是否有 unauthorized/offline 设备 ──
    raw_devices = ADBController._get_all_adb_devices_raw()
    unauthorized = [d for d in raw_devices if d["status"] == "unauthorized"]
    offline = [d for d in raw_devices if d["status"] == "offline"]

    if unauthorized:
      serials = ", ".join(d["serial"] for d in unauthorized)
      logger.error(
        "🔐 检测到设备 [%s] 状态为 unauthorized！\n"
        "   请在手机屏幕上点击「允许 USB 调试」弹窗，勾选「始终允许」后点确定。\n"
        "   如果没有弹窗，请到 设置→开发者选项→撤销 USB 调试授权，然后重新插拔数据线。",
        serials
      )
      return ""

    if offline:
      serials = ", ".join(d["serial"] for d in offline)
      logger.error(
        "📴 检测到设备 [%s] 状态为 offline！\n"
        "   请尝试：1) 重新插拔 USB 线  2) 关闭手机 USB 调试后重新打开  3) 换一根数据线",
        serials
      )
      return ""

    # ── 第5步：macOS USB 层面诊断——手机插了但 adb 完全看不到 ──
    usb_androids = ADBController._check_usb_android_devices()
    if usb_androids:
      logger.error(
        "📱 macOS 已识别到 USB Android 设备: %s\n"
        "   但 ADB 完全看不到！请逐项检查：\n"
        "   1. 手机「设置→开发者选项→USB 调试」是否已开启\n"
        "   2. USB 连接模式是否选择了「文件传输(MTP)」而非「仅充电」\n"
        "   3. 手机屏幕是否有「允许 USB 调试」弹窗未点确认\n"
        "   4. 数据线是否支持数据传输（非纯充电线）\n"
        "   5. 如果是三星手机，还需在开发者选项中关闭「自动拦截」",
        ", ".join(usb_androids)
      )
    else:
      logger.error(
        "❌ 未检测到任何 ADB 设备！\n"
        "   • 如果用模拟器：请确认 MuMu/雷电 等已启动\n"
        "   • 如果用手机：请用数据线连接，并确认 USB 调试已开启\n"
        "   • 运行 adb devices 查看设备状态"
      )

    return ""

  @staticmethod
  def _pick_best_device(devices: list, preferred_device: str = None) -> str:
    """从在线设备列表中选出最合适的一个"""
    if len(devices) == 1:
      return devices[0]

    if preferred_device and preferred_device in devices:
      return preferred_device

    # 多个设备时，优先实体机
    physical_devices = [
      d for d in devices
      if not (d.startswith("127.0.0.1") or d.startswith("emulator")
              or d.startswith("localhost") or d.startswith("10.0.2."))
    ]
    if physical_devices:
      return physical_devices[0]

    return devices[0]

  @staticmethod
  def get_all_online_devices() -> list:
    """获取所有当前在线的 device 列表（仅状态为 device 的）"""
    devices = []
    try:
      result = subprocess.run(["adb", "devices"], capture_output=True, timeout=5, text=True)
      lines = result.stdout.strip().split('\n')
      for line in lines[1:]:
        parts = line.strip().split()
        if len(parts) == 2 and parts[1] == 'device':
          devices.append(parts[0])
    except Exception as e:
      logger.error("执行 adb devices 出错: %s", e)
    return devices

  # 模拟器品牌指纹表（基于 GitHub 社区方案 + getprop 属性匹配）
  # 格式：(getprop 属性名, 匹配关键词(小写), 品牌标签)
  # 为什么用 getprop 而非端口：端口不固定（MuMu 多开会变），属性指纹更可靠
  _EMULATOR_FINGERPRINTS = [
    ("ro.product.brand",        "nox",         "夜神模拟器"),
    ("ro.product.manufacturer", "nox",         "夜神模拟器"),
    ("ro.nox.version",          "",            "夜神模拟器"),       # 夜神专属属性，存在即命中
    ("ro.product.brand",        "bluestacks",  "蓝叠模拟器"),
    ("ro.product.manufacturer", "bluestacks",  "蓝叠模拟器"),
    ("ro.product.board",        "memu",        "逍遥模拟器"),
    ("ro.product.manufacturer", "microvirt",   "逍遥模拟器"),
    ("ro.product.brand",        "netease",     "MuMu 模拟器"),     # MuMu 旧版
    ("ro.product.manufacturer", "netease",     "MuMu 模拟器"),
    ("ro.mumu.version",         "",            "MuMu 模拟器"),     # MuMu 专属属性
    # MuMu 12 实测：brand/manufacturer 全部伪装成 Xiaomi，无 ro.mumu.version
    # 唯一指纹：ro.build.hv.platform=qemu（真机和其他主流模拟器无此属性）
    ("ro.build.hv.platform",    "qemu",        "MuMu 模拟器"),
    ("ro.product.manufacturer", "changwan",    "雷电模拟器"),       # 雷电（畅玩）
    ("ro.product.brand",        "ldinc",       "雷电模拟器"),
    ("ro.ldplayer.version",     "",            "雷电模拟器"),       # 雷电专属属性
    ("ro.hardware",             "vbox86",      "通用 VBox 模拟器"),
    ("ro.hardware",             "goldfish",    "Android AVD"),
    ("ro.hardware",             "ranchu",      "Android AVD"),
    ("ro.kernel.qemu",          "1",           "QEMU 模拟器"),     # 通用 QEMU 兜底
  ]

  @staticmethod
  def get_device_info(device_serial: str) -> dict:
    """
    通过 ADB 查询设备详细信息（品牌/型号/安卓版本/分辨率/模拟器品牌）。
    返回字典，查询失败的字段为空字符串。
    """
    info = {
      "serial": device_serial,
      "brand": "",
      "model": "",
      "android_version": "",
      "sdk_version": "",
      "resolution": "",
      "device_type": "",      # 物理真机 / 模拟器
      "emulator_brand": "",   # 具体模拟器品牌（仅模拟器有值）
    }

    # 根据设备地址特征初步判断类型
    _emu_prefixes = ("127.0.0.1", "emulator", "localhost", "10.0.2.")
    is_emu_by_addr = any(device_serial.startswith(p) for p in _emu_prefixes)
    info["device_type"] = "模拟器" if is_emu_by_addr else "物理真机"

    # 批量读取设备属性
    prop_keys = {
      "brand": "ro.product.brand",
      "model": "ro.product.model",
      "android_version": "ro.build.version.release",
      "sdk_version": "ro.build.version.sdk",
    }
    for field, prop in prop_keys.items():
      try:
        result = subprocess.run(
          ["adb", "-s", device_serial, "shell", "getprop", prop],
          capture_output=True, text=True, timeout=3
        )
        val = result.stdout.strip()
        if val:
          info[field] = val
      except Exception:
        pass

    # 查询屏幕分辨率
    try:
      result = subprocess.run(
        ["adb", "-s", device_serial, "shell", "wm", "size"],
        capture_output=True, text=True, timeout=3
      )
      for line in result.stdout.strip().split("\n"):
        if "size" in line.lower():
          info["resolution"] = line.split(":")[-1].strip()
          break
    except Exception:
      pass

    # 模拟器品牌指纹识别：遍历指纹表逐项检查
    if is_emu_by_addr:
      for prop_name, keyword, brand_label in ADBController._EMULATOR_FINGERPRINTS:
        try:
          result = subprocess.run(
            ["adb", "-s", device_serial, "shell", "getprop", prop_name],
            capture_output=True, text=True, timeout=3
          )
          val = result.stdout.strip().lower()
          if not val:
            continue
          # keyword 为空表示"属性存在即命中"（如 ro.nox.version）
          if keyword == "" or keyword in val:
            info["emulator_brand"] = brand_label
            info["device_type"] = brand_label  # 覆盖为具体品牌
            break
        except Exception:
          pass

    return info

  def __init__(self, config: AppConfig = None):
    if config is None:
      # 如果没有传入 config，则从环境变量加载
      config = AppConfig.from_env()
    self.config = config

    # 如果配置值为默认的 16384 或为空，优先尝试自动提取有效真实地址
    # 智能诊断在线设备
    self.device = self.config.ADB_DEVICE
    auto_dev = self.auto_detect_device(preferred_device=self.device)
    if auto_dev:
      if self.device != auto_dev:
        logger.info("自动检测并切换到可用在线设备: %s (原配置: %s)", auto_dev, self.device)
      self.device = auto_dev
    else:
      if not hasattr(self, 'device') or not self.device:
        self.device = "127.0.0.1:16384"
        logger.warning("未能自动检测到在线设备，使用默认地址: %s", self.device)
        
    self._adb_prefix = ["adb", "-s", self.device]
    self._uia2_session_id = None
    self._uia2_proc = None        # am instrument 后台进程
    self._uia2_heartbeat_thread = None  # session 心跳保活线程

    if not self.is_alive():
      logger.error("ADB 设备 %s 不可达，请检查 MuMu 和 adb connect", self.device)
      raise ConnectionError(f"ADB 设备 {self.device} 不可达")
    logger.info("ADB 连接成功: %s", self.device)

    # 根据设备地址特征自动判断是否为真实物理手机（非模拟器）
    _emu_prefixes = ("127.0.0.1", "emulator", "localhost", "10.0.2.")
    self.is_physical_device = not any(self.device.startswith(p) for p in _emu_prefixes)
    logger.info("设备类型: %s", "物理真机" if self.is_physical_device else "模拟器")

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
    # adb screencap 实测需要 10-12 秒（MuMu 模拟器），timeout 必须 > 12
    png_data = self._run(["exec-out", "screencap", "-p"], timeout=20)
    if not png_data or len(png_data) < 100:
      logger.warning("截图数据异常，大小: %d bytes", len(png_data))
      return None
    try:
      return Image.open(io.BytesIO(png_data))
    except Exception as e:
      logger.error("截图解析失败: %s", e)
      return None

  def tap(self, x: int, y: int):
    """触屏点击 (使用短时 swipe 模拟真实触控，防屏蔽)
    
    自动添加 ±5px 随机偏移，模拟真人手指不精确点击
    """
    # 防封：每次点击加 ±5px 随机偏移，避免机器级精度暴露自动化
    dx = random.randint(-5, 5)
    dy = random.randint(-5, 5)
    x2, y2 = max(0, x + dx), max(0, y + dy)
    self._run(["shell", "input", "swipe", str(x2), str(y2), str(x2), str(y2), "50"])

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

    新用户首次使用时会自动安装。安装完成后写入缓存标记，
    后续启动直接跳过 pm list packages（避免每次启动 20s 阻塞）
    """
    # 读取缓存标记：APK 已安装时直接跳过（pm list packages 很慢）
    _cache_file = Path(__file__).parent.parent / ".uia2_installed"
    if _cache_file.exists():
      return

    # 首次检测
    logger.info("首次运行，检测 UIA2 APK 安装状态...")
    installed = self._run_text(["shell", "pm", "list", "packages"], timeout=25)
    missing = []
    for pkg, apk_file in _REQUIRED_PACKAGES:
      if f"package:{pkg}" not in installed:
        missing.append((pkg, apk_file))

    if not missing:
      # 全部已安装，写入缓存标记，后续跳过
      _cache_file.touch()
      return

    logger.info("正在安装必要组件（共 %d 个）...", len(missing))
    all_ok = True
    for pkg, apk_file in missing:
      apk_path = _APK_DIR / apk_file
      if not apk_path.exists():
        logger.error("APK 文件缺失: %s", apk_path)
        all_ok = False
        continue
      logger.info("安装 %s ...", pkg)
      result = self._run_text(
        ["install", "-r", "-g", str(apk_path)], timeout=60
      )
      if "Success" in result:
        logger.info("✅ %s 安装成功", pkg)
      else:
        logger.error("❌ %s 安装失败: %s", pkg, result[:100])
        all_ok = False

    if all_ok:
      # 所有 APK 安装成功，写入缓存标记，后续跳过检测
      _cache_file.touch()
      logger.info("UIA2 APK 安装完成，已写入缓存标记 .uia2_installed")


  # ==================== UIA2 HTTP 剪贴板输入 ====================

  def _start_uia2_heartbeat(self):
    """
    心跳保活：每 30s 主动 ping UIA2 session
    UIA2 server 在 60s 无操作后会自动回收 session。
    EasyOCR 初始化需要 ~65s，就会鑭射到心跳窗口内，这个线程决将该问题解决。
    """
    # 如果已有心跳线程在跑，先安全停止旧的
    if self._uia2_heartbeat_thread and self._uia2_heartbeat_thread.is_alive():
      return

    def _heartbeat():
      while self._uia2_session_id:
        try:
          requests.get(
            f"{_UIA2_BASE_URL}/session/{self._uia2_session_id}",
            timeout=2
          )
        except Exception:
          pass
        # 每 30s 一次，使用 0.5s 小步进待退出信号（session_id 被清空）
        for _ in range(60):
          if not self._uia2_session_id:
            return
          time.sleep(0.5)

    self._uia2_heartbeat_thread = threading.Thread(
      target=_heartbeat, daemon=True, name="UIA2-Heartbeat"
    )
    self._uia2_heartbeat_thread.start()
    logger.debug("UIA2 心跳保活线程已启动（每 30s ping）")

  def _kill_uia2_server(self):
    """完全清理 UIA2 server：杀进程 + 移除端口转发"""
    if self._uia2_proc:
      try:
        self._uia2_proc.terminate()
        self._uia2_proc.wait(timeout=3)
      except Exception:
        try:
          self._uia2_proc.kill()
        except Exception:
          pass
      self._uia2_proc = None
    # 杀设备端残留的 instrument 进程
    self._run(["shell", "am", "force-stop", "io.appium.uiautomator2.server"])
    self._run(["shell", "am", "force-stop", "io.appium.uiautomator2.server.test"])
    # 移除旧的端口转发
    self._run(["forward", "--remove", f"tcp:{_UIA2_LOCAL_PORT}"])
    self._uia2_session_id = None

  def _ensure_uia2_server(self):
    """
    确保 UIA2 server 在设备上运行

    通过 am instrument 启动（和 Appium 一样的机制，但不需要 Node.js）
    UIA2 server 运行在 Instrumentation 上下文中，有剪贴板权限
    session 失效时完全清理旧进程再重建，启动后轮询等待（最多 8 秒）
    """
    # 检查是否已有 session
    if self._uia2_session_id:
      try:
        resp = requests.get(
          f"{_UIA2_BASE_URL}/session/{self._uia2_session_id}",
          timeout=2
        )
        if resp.status_code == 200:
          return True
      except Exception:
        pass
      # session 已失效，完全清理
      logger.warning("UIA2 session 已失效，清理后重建...")
      self._kill_uia2_server()

    # 启动前先确保旧进程已清理
    self._kill_uia2_server()

    logger.info("启动 UIA2 server（剪贴板通道）...")

    # 1. 端口转发（先于 instrument 启动，确保转发通道就绪）
    self._run(["forward", f"tcp:{_UIA2_LOCAL_PORT}", f"tcp:{_UIA2_DEVICE_PORT}"])

    # 2. 后台启动 am instrument
    cmd = self._adb_prefix + [
      "shell", "am", "instrument", "-w",
      "-e", "disableAnalytics", "true",
      _UIA2_INSTRUMENT
    ]
    self._uia2_proc = subprocess.Popen(
      cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )

    # 3. 轮询等待 UIA2 server 启动就绪（最多 35 秒，MuMu 模拟器实测需要约 26s）
    for i in range(70):
      time.sleep(0.5)
      try:
        resp = requests.get(
          f"http://127.0.0.1:{_UIA2_LOCAL_PORT}/wd/hub/status",
          timeout=1
        )
        if resp.status_code == 200:
          logger.debug("UIA2 server 就绪（等待 %.1fs）", (i + 1) * 0.5)
          break
      except Exception:
        continue
    else:
      logger.error("UIA2 server 启动超时（35s）")
      return False

    # 4. 创建 session
    try:
      resp = requests.post(
        f"{_UIA2_BASE_URL}/session",
        json={"capabilities": {"firstMatch": [{"platformName": "android"}]}},
        timeout=10
      )
      data = resp.json()
      self._uia2_session_id = data.get("sessionId")
      
      # [核心修复]：直播间有不停滚动的弹幕和视频流
      # UIA2 默认会等待 Window 渲染 idle (静止) 才去查找元素，这在直播间会导致永久死锁阻塞直至超时！
      # 我们必须强制将 waitForIdleTimeout 设置为 0，让 UIA2 忽略任何动画强行并发检索：
      idle_resp = requests.post(
        f"{_UIA2_BASE_URL}/session/{self._uia2_session_id}/appium/settings",
        json={"settings": {"waitForIdleTimeout": 0}},
        timeout=3
      )
      if idle_resp.status_code != 200:
        logger.warning("设置 waitForIdleTimeout=0 失败 (HTTP %d)，旧版 UIA2 可能不支持", idle_resp.status_code)
      
      logger.info("UIA2 剪贴板通道就绪 (session=%s), 已禁用 Idle 等待", self._uia2_session_id)
      
      # [心跳保活]：UIA2 server 在 60s 无操作后会自动回收 session
      # 启动一个后台线程每 30s ping 一次，防止因 EasyOCR 初始化等耗时操作导致 session 中途过期
      self._start_uia2_heartbeat()
      
      return True
    except Exception as e:
      logger.error("UIA2 session 创建失败: %s", e)
      return False

  def input_text(self, text: str) -> bool:
    """
    输入中文文本，返回是否成功（隐写粘贴引擎）

    方案：备份原剪贴板 -> UIA2 HTTP set_clipboard -> ADB keyevent PASTE -> 恢复原剪贴板
    确保既能输入中文，又不污染用户的剪贴板记录。
    """
    if not self._ensure_uia2_server():
      logger.error("无法输入文本：UIA2 server 不可用")
      return False

    try:
      # 1. 备份原剪贴板内容
      original_clip = self.get_clipboard()

      # 2. 注入要发送的文本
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

      time.sleep(0.2) # 等待剪贴板生效

      # 3. 触发系统粘贴快捷键 KEYCODE_PASTE = 279
      self._run(["shell", "input", "keyevent", "279"])
      logger.debug("已执行纯模拟粘贴: %s", text[:20])

      time.sleep(0.3) # 等待粘贴动作完成

      # 4. 恢复原剪贴板内容，实现隐写（空字符串时跳过，避免无意义写入）
      if original_clip is not None and original_clip != "":
        b64_orig = base64.b64encode(original_clip.encode("utf-8")).decode("ascii")
        requests.post(
          f"{_UIA2_BASE_URL}/session/{self._uia2_session_id}"
          "/appium/device/set_clipboard",
          json={"contentType": "plaintext", "content": b64_orig},
          timeout=5
        )
        logger.debug("已恢复设备原剪贴板内容 (隐写完成)")

      return True

    except Exception as e:
      logger.error("隐写引擎注入失败: %s", e)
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

  def find_element_by_selector(self, selector: str) -> str | None:
    """
    通过 UIA2 selector 查找 UI 元素，返回 elementId
    注意：调用方需确保 UIA2 session 已就绪
    """
    if not self._uia2_session_id:
      return None
    try:
      resp = requests.post(
        f"{_UIA2_BASE_URL}/session/{self._uia2_session_id}/element",
        json={
          "using": "android uiautomator",
          "value": selector
        },
        timeout=5
      )
      if resp.status_code == 200:
        data = resp.json()
        value = data.get("value", {})
        if isinstance(value, dict):
          element_id = value.get("ELEMENT") or value.get("element-6066-11e4-a52e-4f735466cecf")
          if element_id:
            return element_id
    except Exception as e:
      logger.debug("UIA2 选择器 '%s' 查询失败: %s", selector, e)
    return None

  def find_element(self, text: str) -> str | None:
    """旧接口兼容：精确匹配文本"""
    return self.find_element_by_selector(f'new UiSelector().text("{text}")')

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
    """旧接口兼容"""
    return self.find_and_click_dynamic(text)
    
  def find_and_click_dynamic(self, keyword_or_list: str | list) -> bool:
    """
    多策略级联查找并点击（防遮挡、适配异形图文按钮）
    A. 精确 text 匹配
    B. 模糊 text 包含匹配
    C. 模糊 Content-desc 包含匹配
    """
    # 前置：确保 UIA2 session 可用，避免在循环中反复检查
    if not self._ensure_uia2_server():
      return False

    keywords = keyword_or_list if isinstance(keyword_or_list, list) else [keyword_or_list]

    for keyword in keywords:
      selectors = [
        f'new UiSelector().text("{keyword}")',
        f'new UiSelector().textContains("{keyword}")',
        f'new UiSelector().descriptionContains("{keyword}")'
      ]
      for sel in selectors:
        element_id = self.find_element_by_selector(sel)
        if element_id:
          if self.click_element(element_id):
            logger.debug("动态定位点击成功 '%s' (策略: %s)", keyword, sel)
            return True

    # 所有关键词全部策略都失败才打一次日志
    logger.debug("UIA2 动态定位全部失败: %s", keywords)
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
