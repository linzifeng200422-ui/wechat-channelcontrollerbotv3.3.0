"""
device_factory.py — 设备统一门面与自动检测工厂

上层业务 (main.py, web/app.py, responder.py) 只与此模块交互。
自动检测优先级:
  1. iOS: 局域网 WDA 探测 + PyAudio "iPhone" 音频设备
  2. Android: ADB 在线设备
  3. 按配置强制指定
"""

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)


class DeviceController:
    """
    设备控制统一门面 — Duck Typing 适配 ADBController 和 AppleDeviceController

    自动模式检测逻辑:
      1. 检查配置是否强制指定设备类型 (DEVICE_TYPE=ios/android)
      2. auto 模式:
         a. 先扫 WDA → 有则切 iOS
         b. 再扫 ADB → 有则用 Android
         c. 都没有 → 报错
    """

    def __init__(self, mode: str = "auto", config=None):
        """
        :param mode: "auto" | "ios" | "android"
        :param config: AppConfig 实例（可选）
        """
        self.mode = mode
        self.config = config
        self._impl = None
        self._device_type = "unknown"
        self._init_impl()

    def _init_impl(self):
        # 配置强制指定
        if self.config:
            forced = getattr(self.config, "DEVICE_TYPE", "auto")
            if forced in ("ios", "android"):
                self.mode = forced
                logger.info("配置强制设备类型: %s", forced)

        # iOS 路径
        if self.mode in ("auto", "ios"):
            ios = self._try_ios()
            if ios:
                self._impl = ios
                self._device_type = "ios"
                logger.info("🍎 已挂载 iOS 控制器 (WDA + USB 音频)")
                return

        # Android 路径
        if self.mode in ("auto", "android"):
            android = self._try_android()
            if android:
                self._impl = android
                self._device_type = "android"
                logger.info("🤖 已挂载 Android ADB 控制器")
                return

        raise RuntimeError(f"❌ 无法初始化设备控制器 (模式: {self.mode})")

    def _try_ios(self):
        """尝试初始化 iOS 控制器"""
        try:
            from core.apple_device_controller import AppleDeviceController, scan_wda_on_wifi, check_iphone_audio_device

            # 快速检测：有 WDA 设备吗？
            wifi_ip = None

            # 如果配置指定了 IP
            if self.config:
                wifi_ip = getattr(self.config, "IOS_WIFI_IP", None)

            if not wifi_ip:
                found = scan_wda_on_wifi(timeout=2.0)
                if found:
                    wifi_ip = found[0]
                else:
                    logger.debug("局域网未发现 WDA 设备，跳过 iOS")
                    return None

            ctrl = AppleDeviceController(wifi_ip=wifi_ip, config=self.config)

            # 检查音频设备（非强制，可能稍后接入）
            audio_dev = check_iphone_audio_device()
            if audio_dev:
                logger.info("🎧 iPhone 音频设备已就绪: %s", audio_dev)
            else:
                logger.warning("⚠️ 未检测到 iPhone 音频设备，请在「音频 MIDI 设置」中启用")

            return ctrl

        except ImportError as e:
            logger.debug("iOS 依赖缺失: %s (pip install wda pyaudio)", e)
            return None
        except Exception as e:
            import traceback
            logger.error("❌ iOS 初始化失败: %s\n%s", e, traceback.format_exc())
            return None

    def _try_android(self):
        """尝试初始化 Android ADB 控制器"""
        try:
            from core.adb_controller import ADBController
            adb = ADBController(config=self.config)
            return adb
        except Exception as e:
            logger.debug("Android ADB 初始化失败: %s", e)
            return None

    @property
    def device_type(self) -> str:
        return self._device_type

    @property
    def is_ios(self) -> bool:
        return self._device_type == "ios"

    @property
    def is_android(self) -> bool:
        return self._device_type == "android"

    @property
    def is_physical_device(self) -> bool:
        if self.is_ios:
            return True
        return getattr(self._impl, "is_physical_device", False)

    @property
    def device(self) -> str:
        """兼容 ADBController 的 .device 属性"""
        return getattr(self._impl, "device", f"{self._device_type}-device")

    def get_device_info(self) -> dict:
        if self.is_ios:
            return {
                "device_type": "物理真机 (iOS WDA)",
                "platform": "iOS",
                "connection": "WiFi WDA + USB Audio",
            }
        if hasattr(self._impl, "get_device_info"):
            dev = getattr(self._impl, "device", "unknown")
            return self._impl.get_device_info(dev)
        return {}

    # ─── Duck Typing 接口透传 ───

    def is_alive(self) -> bool:
        return self._impl.is_alive()

    def screenshot(self):
        return self._impl.screenshot()

    def tap(self, x: int, y: int):
        self._impl.tap(x, y)

    def input_text(self, text: str) -> bool:
        return self._impl.input_text(text)

    def press_enter(self):
        self._impl.press_enter()

    def press_back(self):
        self._impl.press_back()

    def get_clipboard(self) -> str:
        if hasattr(self._impl, "get_clipboard"):
            return self._impl.get_clipboard()
        return ""

    def find_element(self, text: str):
        return self._impl.find_element(text)

    def click_element(self, element_id: str) -> bool:
        if hasattr(self._impl, "click_element"):
            return self._impl.click_element(element_id)
        return False

    def find_and_click(self, text: str) -> bool:
        if hasattr(self._impl, "find_and_click"):
            return self._impl.find_and_click(text)
        return False

    def find_and_click_dynamic(self, keyword_or_list) -> bool:
        if hasattr(self._impl, "find_and_click_dynamic"):
            return self._impl.find_and_click_dynamic(keyword_or_list)
        # 降级
        kw_list = keyword_or_list if isinstance(keyword_or_list, list) else [keyword_or_list]
        for kw in kw_list:
            if self.find_and_click(kw):
                return True
        return False

    def get_current_activity(self) -> str:
        if hasattr(self._impl, "get_current_activity"):
            return self._impl.get_current_activity()
        return f"{self._device_type}.unknown"

    def cleanup(self):
        if hasattr(self._impl, "cleanup"):
            self._impl.cleanup()

    # ─── iOS 音频 ───

    def start_ios_audio(self, chunk_seconds: int = 5, output_dir: str = "/tmp/ios_audio_chunks"):
        """启动 iOS 音频录制（仅 iOS 模式）"""
        if self.is_ios and hasattr(self._impl, "start_audio_recording"):
            return self._impl.start_audio_recording(chunk_seconds, output_dir)
        return False

    def stop_ios_audio(self):
        if self.is_ios and hasattr(self._impl, "stop_audio_recording"):
            self._impl.stop_audio_recording()

    # ─── 设备枚举（供 Web 检测接口）───

    @staticmethod
    def enumerate_devices() -> dict:
        """返回所有可用设备列表，供 Web API 调用"""
        result = {"android": [], "ios": []}

        # Android
        try:
            from core.adb_controller import ADBController
            result["android"] = ADBController.get_all_online_devices()
        except Exception:
            pass

        # iOS
        try:
            from core.apple_device_controller import scan_wda_on_wifi, check_iphone_audio_device
            ios_ips = scan_wda_on_wifi(timeout=2.0)
            audio = check_iphone_audio_device()
            for ip in ios_ips:
                result["ios"].append({
                    "ip": ip,
                    "audio_ready": audio is not None,
                    "audio_device": audio,
                })
        except Exception:
            pass

        return result
