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
    import Vision
    import CoreFoundation
except ImportError:
    Quartz = None
    CG = None
    NSPasteboard = None
    Vision = None
    CoreFoundation = None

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

    def press_back(self):
        """模拟滑动返回 (从屏幕左边缘向右滑)"""
        win_info = self._find_window()
        if not win_info:
            return
            
        start_x = win_info["x"] + 10
        start_y = win_info["y"] + int(win_info["h"] / 2)
        end_x = win_info["x"] + int(win_info["w"] / 2)
        end_y = start_y
        
        self._swipe_native(start_x, start_y, end_x, end_y)

    def _swipe_native(self, sx: int, sy: int, ex: int, ey: int, duration: float = 0.2):
        """底层的 Quartz 鼠标滑动发包"""
        steps = int(duration * 60) # 60fps
        
        # Mouse Down
        point_start = CG.CGPoint(sx, sy)
        ev_down = CG.CGEventCreateMouseEvent(None, CG.kCGEventLeftMouseDown, point_start, CG.kCGMouseButtonLeft)
        CG.CGEventPost(CG.kCGHIDEventTap, ev_down)
        time.sleep(0.01)
        
        # Dragging
        for i in range(1, steps + 1):
            curr_x = sx + (ex - sx) * (i / steps)
            curr_y = sy + (ey - sy) * (i / steps)
            point_drag = CG.CGPoint(curr_x, curr_y)
            ev_drag = CG.CGEventCreateMouseEvent(None, CG.kCGEventLeftMouseDragged, point_drag, CG.kCGMouseButtonLeft)
            CG.CGEventPost(CG.kCGHIDEventTap, ev_drag)
            time.sleep(duration / steps)
            
        # Mouse Up
        point_end = CG.CGPoint(ex, ey)
        ev_up = CG.CGEventCreateMouseEvent(None, CG.kCGEventLeftMouseUp, point_end, CG.kCGMouseButtonLeft)
        CG.CGEventPost(CG.kCGHIDEventTap, ev_up)

    # ==================== Vision OCR 与动态定位 ====================
    
    def ocr_screen(self) -> list:
        """
        截取镜像屏幕并进行原生 OCR 识别
        返回结构: [{"text": "识别的文字", "x": 屏幕x, "y": 屏幕y, "w": 宽, "h": 高}, ...]
        """
        img = self.screenshot()
        if not img or not Vision:
            return []
            
        # 转换为 Vision 需要的数据格式
        img_bytes = BytesIO()
        img.save(img_bytes, format="PNG")
        image_data = img_bytes.getvalue()
        
        # 结果槽
        results = []
        
        def _request_handler(request, error):
            if error:
                logger.error(f"Vision OCR Error: {error}")
                return
            observations = request.results()
            if not observations:
                return
                
            win_info = self._window_info
            win_w = win_info["w"]
            win_h = win_info["h"]
                
            for obs in observations:
                # 获取文字最精准的候选项
                top_candidate = obs.topCandidates_(1)
                if not top_candidate:
                    continue
                text_val = top_candidate[0].string()
                
                # Vision 坐标系是相对于左下角 (0, 0), 而 macOS/Image 是左上角
                # boundBox 取值 0.0 - 1.0
                bbox = obs.boundingBox()
                
                # 转换到镜像窗口相对坐标(左上角为0,0)
                rel_x = int(bbox.origin.x * win_w)
                rel_y = int((1.0 - bbox.origin.y - bbox.size.height) * win_h)
                rel_w = int(bbox.size.width * win_w)
                rel_h = int(bbox.size.height * win_h)
                
                results.append({
                    "text": text_val,
                    "x": rel_x,    # 相对窗口左上角 x
                    "y": rel_y,    # 相对窗口左上角 y
                    "w": rel_w,
                    "h": rel_h,
                    "center_x": rel_x + rel_w // 2,
                    "center_y": rel_y + rel_h // 2
                })

        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(image_data, None)
        request = Vision.VNRecognizeTextRequest.alloc().initWithCompletionHandler_(_request_handler)
        
        # 设置支持中文 (zh-Hans, en-US)
        request.setRecognitionLanguages_(["zh-Hans", "zh-Hant", "en-US"])
        request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        request.setUsesLanguageCorrection_(True)
        
        # 只有最新的 pyobjc 才好包装 error，简单的处理即可
        success, error = handler.performRequests_error_([request], None)
        if not success:
            logger.error(f"OCR Execute Failed: {error}")
            
        return results

    def find_and_click(self, text_or_list: str | list) -> bool:
        """
        通过屏幕 OCR 查找指定文字并点击其中心点
        适配 adb_controller 的级联查找习惯
        """
        if not self._find_window():
            return False
            
        targets = text_or_list if isinstance(text_or_list, list) else [text_or_list]
        boxes = self.ocr_screen()
        
        for tgt in targets:
            tgt_lower = tgt.lower()
            # 完整匹配优先
            for b in boxes:
                if b["text"].lower() == tgt_lower:
                    self.tap(b["center_x"], b["center_y"])
                    logger.debug(f"OCR 点击成功 (完整匹配): '{tgt}'")
                    return True
                    
            # 包含匹配兜底
            for b in boxes:
                if tgt_lower in b["text"].lower() or b["text"].lower() in tgt_lower:
                    self.tap(b["center_x"], b["center_y"])
                    logger.debug(f"OCR 点击成功 (包含匹配): '{tgt}' at '{b['text']}'")
                    return True
                    
        return False
        
    def find_element(self, text: str) -> str | None:
        """
        兼容 ADB 方法: 如果找到就返回个坐标字符串, 因为没有 xml id
        """
        boxes = self.ocr_screen()
        for b in boxes:
            if text in b["text"]:
                return f"{b['center_x']},{b['center_y']}"
        return None

if __name__ == '__main__':
    logging.basicConfig(level=logging.DEBUG)
    ctrl = IOSMirrorController()
    if ctrl.is_alive():
        print("找到了 iOS 镜像窗口！")
        
        # 测一下 OCR
        # t0 = time.time()
        # ocr_res = ctrl.ocr_screen()
        # print(f"OCR 耗时: {time.time()-t0:.2f}s, 结果: {len(ocr_res)} 条")
        # for b in ocr_res:
            # print(f" - {b['text']} @ ({b['x']}, {b['y']})")
    else:
        print("未开启镜像窗口或缺乏权限")
