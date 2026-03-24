"""
ios_wda_controller.py — 基于 WebDriverAgent (WDA) 的群控控制层

原理：
1. iPhone 运行 WDA (通过 Xcode 安装或 tidevice 启动)
2. Mac 通过 `tidevice relay <本地端口> 8100` 或 WDA WIFI 地址建立 HTTP 通信
3. 通过标准的 WDA HTTP API 执行截图、点击、输入等操作，完全后台运行，不抢占 Mac 鼠标焦点
4. 支持传入不同端口（或 UDID），天然支持多机并发群控

所需依赖: requests, Pillow
"""

import time
import base64
import logging
import io
import requests
from typing import Optional, Union, List
from PIL import Image

logger = logging.getLogger(__name__)

class IOSWDAController:
    """基于 WebDriverAgent 的 iOS 设备控制器 (支持群控)"""

    def __init__(self, device_url: str = "http://localhost:8100", device_udid: str = None):
        """
        初始化 WDA 控制器
        :param device_url: WDA 服务地址，例如局域网 IP 或本地 relay 端口 (如 http://127.0.0.1:8101)
        :param device_udid: 设备的唯一识别码（选填，未来若想在内部集成 tidevice 启动可传入）
        """
        self.base_url = device_url.rstrip('/')
        self.udid = device_udid
        self._session_id = None
        
        # 测试连通性
        if not self.is_alive():
            logger.warning(f"WDA 服务 {self.base_url} 不可达。请确认已挂载 tidevice relay 或 WDA 已启动。")
        else:
            self._init_session()

    def is_alive(self) -> bool:
        """检查 WDA Server 是否存活"""
        try:
            resp = requests.get(f"{self.base_url}/status", timeout=3)
            return resp.status_code == 200 and resp.json().get("state") == "success"
        except Exception:
            return False

    def _init_session(self):
        """初始化一个 Session 以便后续进行 UI 树查找等（有些操作必须有 Session）"""
        try:
            resp = requests.post(f"{self.base_url}/session", json={"capabilities": {}}, timeout=5)
            if resp.status_code == 200:
                self._session_id = resp.json().get("sessionId")
                logger.debug(f"WDA Session 初始化成功: {self._session_id}")
        except Exception as e:
            logger.error(f"WDA Session 初始化失败: {e}")

    # ==================== 屏幕与交互 ====================

    def screenshot(self) -> Optional[Image.Image]:
        """截取手机屏幕并返回 PIL Image"""
        try:
            resp = requests.get(f"{self.base_url}/screenshot", timeout=5)
            if resp.status_code == 200:
                value = resp.json().get("value")
                if value:
                    img_data = base64.b64decode(value)
                    return Image.open(io.BytesIO(img_data))
        except Exception as e:
            logger.error(f"截图失败: {e}")
        return None

    def tap(self, x: int, y: int):
        """根据坐标点击（直接调 WDA sessionId/window/XX 比较麻烦，这里调 /wda/tap）"""
        if not self._session_id:
            self._init_session()
            
        try:
            url = f"{self.base_url}/session/{self._session_id}/wda/tap/0"
            payload = {"x": x, "y": y}
            requests.post(url, json=payload, timeout=3)
        except Exception as e:
            logger.error(f"点击失败 ({x}, {y}): {e}")

    def press_enter(self):
        """点击键盘回车/Send"""
        # WDA 提供的输入键功能
        try:
            url = f"{self.base_url}/session/{self._session_id}/wda/keys"
            # WDA 中传入单独的 \n 可以模拟点击键盘上的 return/发送
            requests.post(url, json={"value": ["\n"]}, timeout=3)
        except Exception as e:
            logger.error(f"点击回车失败: {e}")

    def press_back(self):
        """模拟在 iOS 上的全屏滑动返回"""
        # (起始X, 起始Y) 到 (结束X, 结束Y)
        try:
            url = f"{self.base_url}/session/{self._session_id}/wda/dragfromtoforduration"
            # 假设从左侧边缘 (10, 300) 滑到 (200, 300)，持续 0.5s
            payload = {
                "fromX": 10, "fromY": 300,
                "toX": 200, "toY": 300,
                "duration": 0.5
            }
            requests.post(url, json=payload, timeout=3)
        except Exception as e:
            logger.error(f"滑动返回失败: {e}")

    def input_text(self, text: str) -> bool:
        """
        向当前焦点输入文字
        WDA 支持原生的 keys API 直接发送中文字符，这是相比 Appium UIA2 的巨大优势。
        """
        if not text:
            return False
            
        try:
            url = f"{self.base_url}/session/{self._session_id}/wda/keys"
            # {"value": ["要", "输", "入", "的", "字"]}，为了省事这里直接传单个字符串数组
            resp = requests.post(url, json={"value": list(text)}, timeout=5)
            return resp.status_code == 200
        except Exception as e:
            logger.error(f"文字输入失败: {e}")
            return False

    def get_clipboard(self) -> str:
        """获取剪贴板 (注：iOS 高版本可能有限制或弹窗)"""
        try:
            resp = requests.post(f"{self.base_url}/wda/getPasteboard", timeout=3)
            # 根据 WDA 返回结构解析
            data = resp.json()
            if data.get("status") == 0:
                b64_str = data.get("value", "")
                if b64_str:
                    return base64.b64decode(b64_str).decode('utf-8')
        except Exception:
            pass
        return ""

    # ==================== 元素查找 ====================
    # 相比 OCR，WDA 最大的优势是可以直接查找原生的 UI 树
    
    def find_element(self, text: str) -> Optional[str]:
        """通过指定文字精确查找元素，返回 elementId"""
        try:
            url = f"{self.base_url}/session/{self._session_id}/element"
            # 这里使用了 WDA 强大的 Predicate 语言寻找元素
            payload = {
                "using": "predicate string",
                "value": f"label == '{text}' OR name == '{text}' OR value == '{text}'"
            }
            resp = requests.post(url, json=payload, timeout=5)
            if resp.status_code == 200:
                data = resp.json().get("value", {})
                return data.get("ELEMENT")
        except Exception as e:
            logger.debug(f"精准查找 '{text}' 失败: {e}")
        return None

    def click_element(self, element_id: str) -> bool:
        """点击指定 element_id"""
        if not element_id:
            return False
        try:
            url = f"{self.base_url}/session/{self._session_id}/element/{element_id}/click"
            resp = requests.post(url, json={}, timeout=3)
            return resp.status_code == 200
        except Exception:
            return False

    def find_and_click(self, text_or_list: Union[str, List[str]]) -> bool:
        """多策略级联匹配并点击（对齐 ADBController 逻辑）"""
        targets = text_or_list if isinstance(text_or_list, list) else [text_or_list]
        
        for tgt in targets:
            # 1. 精确匹配
            try:
                url = f"{self.base_url}/session/{self._session_id}/element"
                payload = {
                    "using": "predicate string",
                    "value": f"label == '{tgt}' OR name == '{tgt}'"
                }
                resp = requests.post(url, json=payload, timeout=3)
                if resp.status_code == 200:
                    element_id = resp.json().get("value", {}).get("ELEMENT")
                    if element_id and self.click_element(element_id):
                        logger.debug(f"WDA 精准点击成功: '{tgt}'")
                        return True
            except Exception:
                pass
                
            # 2. 包含匹配 (CONTAINS)
            try:
                url = f"{self.base_url}/session/{self._session_id}/element"
                payload = {
                    "using": "predicate string",
                    "value": f"label CONTAINS '{tgt}' OR name CONTAINS '{tgt}'"
                }
                resp = requests.post(url, json=payload, timeout=3)
                if resp.status_code == 200:
                    element_id = resp.json().get("value", {}).get("ELEMENT")
                    if element_id and self.click_element(element_id):
                        logger.debug(f"WDA 模糊点击成功: '{tgt}'")
                        return True
            except Exception:
                pass

        return False

if __name__ == '__main__':
    logging.basicConfig(level=logging.DEBUG)
    ctrl = IOSWDAController(device_url="http://localhost:8100")
    if ctrl.is_alive():
        print("WDA 服务可达！")
        img = ctrl.screenshot()
        if img:
            print(f"成功获取截图！尺寸: {img.size}")
    else:
        print("WDA 服务连接失败，请用 tidevice 启动或检查端口。")
