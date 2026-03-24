"""
device_factory.py — 设备统一门面与工厂

上层业务（如 Responder, Web, TestScripts）只应与此模块交互，
无需关心底层是 ADBController 还是 IOSMirrorController。
"""
import logging
import os
from PIL import Image

logger = logging.getLogger(__name__)

class DeviceController:
    """抽象的设备操作门面，适配 ADB 和 iOS 镜像"""
    
    def __init__(self, mode: str = "auto"):
        """
        :param mode: "auto", "android", "ios"
        """
        self.mode = mode
        self._impl = None
        self._init_impl()
        
    def _init_impl(self):
        # 如果指定了 iOS 或 Auto，且处于 macOS 环境，则优先尝试挂载 iOS 镜像
        if self.mode in ["auto", "ios"] and os.uname().sysname == "Darwin":
            try:
                from .ios_mirror_controller import IOSMirrorController
                ios = IOSMirrorController()
                if ios.is_alive():
                    self._impl = ios
                    self.mode = "ios"
                    logger.info("已自动挂载 iOS iPhone 镜像控制器")
                    return
            except Exception as e:
                logger.debug(f"尝试加载 iOS 控制器失败: {e}")
                
        # 兜底：如果不是强制 iOS，则挂载 Android ADB 控制器
        if self.mode in ["auto", "android"]:
            from .adb_controller import ADBController # 注意你后面如果要把核心挪过来，这里需要对应路径
            self._impl = ADBController()
            self.mode = "android"
            logger.info("已挂载 Android ADB 控制器")
            return
            
        raise RuntimeError(f"无法初始化设备控制器 (请求模式: {self.mode})")

    @property
    def is_physical_device(self) -> bool:
        if self.mode == "ios":
            return True # iOS 镜像必然是真机
        return getattr(self._impl, "is_physical_device", False)
        
    def get_device_info(self) -> dict:
        if self.mode == "ios":
            return {"device_type": "物理真机(iOS 镜像)", "platform": "iOS"}
        # 透传 ADB 属性
        dev = getattr(self._impl, "device", "unknown")
        return getattr(self._impl, "get_device_info", lambda x: {})(dev)

    # ==================== 接口约束 ====================
    def is_alive(self) -> bool:
        return self._impl.is_alive()

    def screenshot(self) -> Image.Image:
        return self._impl.screenshot()

    def tap(self, x: int, y: int):
        self._impl.tap(x, y)

    def press_enter(self):
        self._impl.press_enter()

    def press_back(self):
        self._impl.press_back()

    def input_text(self, text: str) -> bool:
        return self._impl.input_text(text)

    def get_clipboard(self) -> str:
        if hasattr(self._impl, "get_clipboard"):
            return self._impl.get_clipboard()
        # iOS 暂未提供安全提取（反向可能会被用户正常剪贴板污染）
        return ""

    def find_element(self, text: str) -> str | None:
        return self._impl.find_element(text)

    def click_element(self, element_id: str) -> bool:
        # iOS 的 find_element 返回的是 "x,y" 坐标串
        if self.mode == "ios" and element_id and "," in element_id:
            x, y = element_id.split(",")
            self.tap(int(x), int(y))
            return True
        if hasattr(self._impl, "click_element"):
            return self._impl.click_element(element_id)
        return False

    def find_and_click(self, text_or_list: str | list) -> bool:
        # ADB Controller 叫 find_and_click_dynamic
        if hasattr(self._impl, "find_and_click_dynamic"):
            return self._impl.find_and_click_dynamic(text_or_list)
        return self._impl.find_and_click(text_or_list)
        
    def get_current_activity(self) -> str:
        if hasattr(self._impl, "get_current_activity"):
            return self._impl.get_current_activity()
        return "com.apple.Mirroring"
