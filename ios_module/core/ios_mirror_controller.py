"""
ios_mirror_controller.py — 基于 macOS iPhone 镜像的控制层

- 环境要求：macOS 15+ (M1+ 芯片), iOS 18+，终端需授权「辅助功能」与「屏幕录制」
- 原理：通过 Quartz 抓取包含 "iPhone Mirroring" 或 "iPhone 镜像" 的窗口
- 操作：利用 CGEvent 注入鼠标事件实现点击/滑动；使用剪贴板与组合键实现中文文本输入

依赖库：
    pip install pyobjc-framework-Quartz pyobjc-core pyperclip Pillow
"""

import time
import base64
import random
import logging
from typing import Optional, Tuple
from io import BytesIO

# --- MacOS 原生库引用 ---
try:
    import Quartz
    import Quartz.CoreGraphics as CG
    from AppKit import NSPasteboard, NSStringPboardType
except ImportError:
    Quartz = None
    CG = None
    NSPasteboard = None

from PIL import Image

logger = logging.getLogger(__name__)

class IOSMirrorController:
    """基于 macOS iPhone 镜像原生窗口的控制器"""

    def __init__(self, window_name_en: str = "iPhone Mirroring", window_name_zh: str = "iPhone 镜像"):
        self.window_name_en = window_name_en
        self.window_name_zh = window_name_zh
        self._window_info = None

        if not Quartz:
            logger.error("缺少 Quartz 依赖，请在 macOS 环境下执行: pip install pyobjc-framework-Quartz")
            raise RuntimeError("Missing Quartz framework")
            
        if not self._find_window():
            logger.warning("未找到 iPhone 镜像窗口。请确保已启动 'iPhone 镜像' App 并且已连接。")

    def is_alive(self) -> bool:
        """检测镜像窗口是否存在"""
        return self._find_window() is not None

    def _find_window(self) -> Optional[dict]:
        """查找 iPhone 镜像的窗口信息，返回包含 (x, y, w, h, id) 的字典"""
        options = CG.kCGWindowListOptionOnScreenOnly | CG.kCGWindowListExcludeDesktopElements
        window_list = CG.CGWindowListCopyWindowInfo(options, CG.kCGNullWindowID)
        
        for win in window_list:
            name = win.get("kCGWindowName", "")
            owner = win.get("kCGWindowOwnerName", "")
            
            # 兼容中英双语的 App 名称
            if self.window_name_en in owner or self.window_name_zh in owner or \
               self.window_name_en in name or self.window_name_zh in name:
                
                bounds = win.get("kCGWindowBounds", {})
                w, h = bounds.get("Width", 0), bounds.get("Height", 0)
                # 排除可能存在的极小控制条(如菜单栏驻留部分)
                if w > 100 and h > 200:
                    info = {
                        "x": bounds.get("X", 0),
                        "y": bounds.get("Y", 0),
                        "w": w,
                        "h": h,
                        "id": win.get("kCGWindowNumber")
                    }
                    self._window_info = info
                    return info
        self._window_info = None
        return None

    def screenshot(self) -> Optional[Image.Image]:
        """截取 iPhone 镜像窗口图像"""
        win_info = self._find_window()
        if not win_info:
            logger.error("无法截图：找不到镜像窗口")
            return None
            
        window_id = win_info["id"]
        # 使用 CGWindowListCreateImage 截取特定 ID 的窗口
        image_ref = CG.CGWindowListCreateImage(
            CG.CGRectNull,
            CG.kCGWindowListOptionIncludingWindow,
            window_id,
            CG.kCGWindowImageBoundsIgnoreFraming | CG.kCGWindowImageNominalResolution
        )
        if not image_ref:
            logger.error("截图失败：无法创建 CGImage")
            return None
            
        # 转为 PIL Image (处理 CGImage -> bitmap 数据)
        # 这里借助 CoreGraphics 原生方法，速度较快
        width = CG.CGImageGetWidth(image_ref)
        height = CG.CGImageGetHeight(image_ref)
        color_space = CG.CGColorSpaceCreateDeviceRGB()
        bytes_per_row = width * 4
        
        # 申请内存，将图像画入 context
        # 在 pyobjc 中通常需要搭配额外的 C 扩展或 numpy 转换
        # 为了极简，我们这里退化为抓取对应区域的全屏图，因为有坐标
        # （真正的高级做法是使用 PyObjC 的 bitmap/CGImageRepresentation 转换）
        
        region = CG.CGRectMake(win_info["x"], win_info["y"], win_info["w"], win_info["h"])
        screen_img_ref = CG.CGWindowListCreateImage(
            region,
            CG.kCGWindowListOptionOnScreenOnly,
            CG.kCGNullWindowID,
            CG.kCGWindowImageDefault
        )
        
        if not screen_img_ref:
            return None
            
        # 借助 Pillow 处理：调用系统自带的 screencapture 区域截图是最稳妥的 Python 方案
        import subprocess
        tmp_path = "/tmp/ios_mirror_capture.png"
        rect_str = f"{win_info['x']},{win_info['y']},{win_info['w']},{win_info['h']}"
        try:
            # mac 内置 screencapture 非常高效 (R=区域)
            subprocess.run(["screencapture", "-R", rect_str, "-x", tmp_path], check=True)
            return Image.open(tmp_path)
        except Exception as e:
            logger.error(f"调用 screencapture 失败: {e}")
            return None

    def tap(self, x: int, y: int):
        """
        在镜像窗口内相对坐标 (x, y) 处点击
        需要加上窗口左上角的偏移量。加入随机扰动防检测。
        """
        win_info = self._find_window()
        if not win_info:
            logger.error("无法点击：找不到镜像窗口")
            return
            
        dx = random.randint(-4, 4)
        dy = random.randint(-4, 4)
        
        abs_x = win_info["x"] + x + dx
        abs_y = win_info["y"] + y + dy
        
        point = CG.CGPoint(abs_x, abs_y)
        
        # Mousedown
        event_down = CG.CGEventCreateMouseEvent(
            None, CG.kCGEventLeftMouseDown, point, CG.kCGMouseButtonLeft
        )
        CG.CGEventPost(CG.kCGHIDEventTap, event_down)
        
        time.sleep(random.uniform(0.05, 0.15))
        
        # Mouseup
        event_up = CG.CGEventCreateMouseEvent(
            None, CG.kCGEventLeftMouseUp, point, CG.kCGMouseButtonLeft
        )
        CG.CGEventPost(CG.kCGHIDEventTap, event_up)

    def input_text(self, text: str) -> bool:
        """
        利用剪贴板机制输入文字（绕过中文输入法阻拦）
        1. 备份原剪贴板
        2. 设置新文字到剪贴板
        3. 模拟 Cmd+V
        4. 恢复原剪贴板内容
        """
        if not self._find_window():
            return False
            
        try:
            pb = NSPasteboard.generalPasteboard()
            # 1. 备份
            old_content = pb.stringForType_(NSStringPboardType)
            
            # 2. 设置新内容
            pb.clearContents()
            pb.setString_forType_(text, NSStringPboardType)
            time.sleep(0.1)
            
            # 3. 模拟 Cmd+V
            # keycode 9 是 'v', flag 0x100000 是 Command
            CG_CMD_FLAG = 0x100000
            
            # KeyDown Cmd
            cmd_down = CG.CGEventCreateKeyboardEvent(None, 55, True) # 55=Cmd
            CG.CGEventPost(CG.kCGHIDEventTap, cmd_down)
            
            # KeyDown 'v' + Cmd
            v_down = CG.CGEventCreateKeyboardEvent(None, 9, True)
            CG.CGEventSetFlags(v_down, CG_CMD_FLAG)
            CG.CGEventPost(CG.kCGHIDEventTap, v_down)
            time.sleep(0.05)
            
            # KeyUp 'v'
            v_up = CG.CGEventCreateKeyboardEvent(None, 9, False)
            CG.CGEventPost(CG.kCGHIDEventTap, v_up)
            
            # KeyUp Cmd
            cmd_up = CG.CGEventCreateKeyboardEvent(None, 55, False)
            CG.CGEventPost(CG.kCGHIDEventTap, cmd_up)
            
            time.sleep(0.2)
            
            # 4. 恢复备份
            if old_content:
                pb.clearContents()
                pb.setString_forType_(old_content, NSStringPboardType)
                
            return True
        except Exception as e:
            logger.error(f"镜像输入文字失败: {e}")
            return False

    def press_enter(self):
        """模拟点击键盘发送/回车 (键码 36)"""
        if not self._find_window():
            return
            
        kv_down = CG.CGEventCreateKeyboardEvent(None, 36, True)
        CG.CGEventPost(CG.kCGHIDEventTap, kv_down)
        time.sleep(0.05)
        kv_up = CG.CGEventCreateKeyboardEvent(None, 36, False)
        CG.CGEventPost(CG.kCGHIDEventTap, kv_up)

if __name__ == '__main__':
    logging.basicConfig(level=logging.DEBUG)
    ctrl = IOSMirrorController()
    if ctrl.is_alive():
        print("找到了 iOS 镜像窗口！")
        # 简单测试一下截图
        img = ctrl.screenshot()
        if img:
            print(f"成功获取截图！尺寸: {img.size}")
    else:
        print("未开启镜像窗口或缺乏权限")
