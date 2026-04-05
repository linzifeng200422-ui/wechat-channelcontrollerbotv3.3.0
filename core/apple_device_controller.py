"""
apple_device_controller.py — 苹果多模态基座 v2.0 适配器

将 AppleMultimodalBase (WiFi WDA + USB 音频) 包装成与 ADBController 一致的接口，
使 Responder / Listener / Web 无需感知底层设备差异。

技术栈:
  眼+手: WiFi → WDA (WebDriverAgent) → wda 库
  耳:    USB → Audio MIDI Setup → PyAudio "iPhone" 设备
"""

import logging
import os
import subprocess
import time
from io import BytesIO
from typing import Optional

from PIL import Image

logger = logging.getLogger(__name__)

# WDA 默认端口
_WDA_PORT = 8100


def _get_cache_path() -> str:
    """返回 WDA IP 缓存文件路径"""
    import pathlib
    cache_dir = pathlib.Path.home() / ".openclaw" / "workspace" / ".cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return str(cache_dir / "wda_ip_cache.txt")


def _load_cached_ip() -> str:
    """读取上次成功的 WDA IP"""
    try:
        path = _get_cache_path()
        if os.path.exists(path):
            ip = open(path).read().strip()
            if ip:
                logger.debug("📦 命中 WDA IP 缓存: %s", ip)
                return ip
    except Exception:
        pass
    return None


def _save_cached_ip(ip: str):
    """保存成功的 WDA IP 到缓存文件"""
    try:
        with open(_get_cache_path(), "w") as f:
            f.write(ip)
        logger.debug("💾 WDA IP 已缓存: %s", ip)
    except Exception as e:
        logger.debug("缓存 WDA IP 失败: %s", e)


def scan_wda_on_wifi(timeout: float = 3.0) -> list[str]:
    """
    扫描局域网内可用的 WDA 设备。
    优先级: 缓存 IP → arp 表 → 全网段兜底
    返回可用的 WDA IP 列表。
    """
    import socket
    import ipaddress

    found = []

    # ── 第 0 步：优先尝试上次缓存的 IP（最快！）──
    cached_ip = _load_cached_ip()
    if cached_ip:
        logger.info("⚡ 优先探测缓存 IP: %s", cached_ip)
        if _probe_wda(cached_ip, timeout=2.0):
            found.append(cached_ip)
            logger.info("✅ 缓存 IP 命中，跳过扫描！")
            return found
        else:
            logger.info("⚠️ 缓存 IP %s 已失效，启动全网扫描...", cached_ip)

    # ── 第 1 步：arp 表扫描 ──
    targets = []
    try:
        result = subprocess.run(
            ["route", "-n", "get", "default"],
            capture_output=True, text=True, timeout=3
        )
        gateway = None
        for line in result.stdout.splitlines():
            if "gateway:" in line:
                gateway = line.split(":")[1].strip()
                break

        if gateway:
            net = ipaddress.ip_network(f"{gateway}/24", strict=False)
            arp_out = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=5).stdout
            for line in arp_out.splitlines():
                import re
                m = re.search(r'\((\d+\.\d+\.\d+\.\d+)\)', line)
                if m:
                    ip = m.group(1)
                    if ipaddress.ip_address(ip) in net:
                        targets.append(ip)
    except Exception as e:
        logger.debug("扫描局域网失败: %s", e)

    # ── 第 2 步：兜底扫描常见网段 ──
    if not targets:
        for subnet in ["192.168.31", "192.168.1", "192.168.0", "10.0.0"]:
            for last in range(100, 200):
                targets.append(f"{subnet}.{last}")

    # ── 第 3 步：并发探测 WDA 端口 ──
    import concurrent.futures
    import socket as _socket

    def _probe(ip):
        if _probe_wda(ip, timeout=timeout):
            found.append(ip)

    with concurrent.futures.ThreadPoolExecutor(max_workers=50) as executor:
        executor.map(_probe, targets)

    # 自动缓存第一个命中的 IP
    if found:
        _save_cached_ip(found[0])

    return found


def _probe_wda(ip: str, timeout: float = 3.0) -> bool:
    """探测单个 IP 是否运行 WDA，返回 True/False"""
    import socket, urllib.request
    s = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        s.connect((ip, _WDA_PORT))
        s.close()
        resp = urllib.request.urlopen(f"http://{ip}:{_WDA_PORT}/status", timeout=2)
        return resp.status == 200
    except Exception:
        return False
    finally:
        if s:
            try:
                s.close()
            except Exception:
                pass


def check_iphone_audio_device() -> Optional[str]:
    """检查 PyAudio 是否能找到 iPhone 音频输入设备，返回设备名。"""
    try:
        import pyaudio
        pa = pyaudio.PyAudio()
        info = pa.get_host_api_info_by_index(0)
        for i in range(info.get("deviceCount")):
            dev = pa.get_device_info_by_host_api_device_index(0, i)
            if dev.get("maxInputChannels", 0) > 0:
                name = dev.get("name", "")
                if "iPhone" in name or "iphone" in name.lower():
                    pa.terminate()
                    return name
        pa.terminate()
    except Exception as e:
        logger.debug("检查 iPhone 音频设备失败: %s", e)
    return None


class AppleDeviceController:
    """
    苹果设备控制器 — 包装 AppleMultimodalBase，接口对齐 ADBController。

    Duck Typing 接口清单:
      is_alive() -> bool
      screenshot() -> Image.Image
      tap(x, y)
      input_text(text) -> bool
      press_enter()
      press_back()
      find_element(text) -> str | None
      click_element(element_id) -> bool
      find_and_click(text) -> bool
      find_and_click_dynamic(keyword_or_list) -> bool
      get_clipboard() -> str
      get_current_activity() -> str
      cleanup()
    """

    def __init__(self, wifi_ip: str = None, wda_port: int = _WDA_PORT, config=None):
        self.config = config
        self.wda_port = wda_port
        self._client = None
        self._is_recording = False
        self._audio_thread = None

        if wifi_ip:
            self._connect(wifi_ip)
        else:
            # 自动扫描
            found = scan_wda_on_wifi(timeout=2.0)
            if found:
                logger.info("🔍 自动发现 iOS 设备: %s", found)
                self._connect(found[0])
            else:
                logger.error("❌ 未在局域网中发现 WDA 设备")

    def _connect(self, wifi_ip: str):
        import wda
        url = f"http://{wifi_ip}:{self.wda_port}"
        try:
            self._client = wda.Client(url)
            status = self._client.status()
            # wda.status() 返回的是通用对象，转 dict 处理
            if hasattr(status, '__dict__'):
                status = dict(status)
            battery = status.get("battery", {}) if isinstance(status, dict) else getattr(status, 'battery', 0)
            if isinstance(battery, dict):
                battery = battery.get("level", 0)
            logger.info("✅ iOS WDA 连接成功: %s (电量: %d%%)", url, int(battery * 100))
        except Exception as e:
            logger.error("❌ WDA 连接失败: %s", e)
            raise

    @property
    def device(self):
        """兼容 ADBController 的 .device 属性"""
        return f"ios-wda:{getattr(self._client, '_session_http', getattr(self._client, '_session_url', 'unknown'))}"

    @property
    def is_physical_device(self):
        return True

    # ─── 核心接口 ───

    def is_alive(self) -> bool:
        if not self._client:
            return False
        try:
            self._client.status()
            return True
        except Exception:
            return False

    def screenshot(self) -> Optional[Image.Image]:
        if not self._client:
            return None
        try:
            raw = self._client.screenshot()
            # wda 截图返回 PNG bytes 或 PIL Image
            if isinstance(raw, bytes):
                return Image.open(BytesIO(raw))
            return raw
        except Exception as e:
            logger.error("iOS 截图失败: %s", e)
            return None

    def tap(self, x: int, y: int):
        if self._client:
            import random
            dx, dy = random.randint(-3, 3), random.randint(-3, 3)
            self._client.click(x + dx, y + dy)

    def input_text(self, text: str) -> bool:
        """通过 WDA 的 set_clipboard + 粘贴 或直接键入"""
        if not self._client:
            return False
        try:
            # 方案 1: WDA 直接键入 (英文可用)
            # 方案 2: 通过剪贴板中转 (中文必须)
            # WDA 没有原生剪贴板 API，用 AppleScript 辅助
            import subprocess
            # 用 osascript 设置系统剪贴板
            escaped = text.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')
            subprocess.run(
                ["osascript", "-e", f'set the clipboard to "{escaped}"'],
                timeout=3, capture_output=True
            )
            time.sleep(0.1)

            # 然后 Cmd+V — 通过 wda 发送快捷键
            # WDA 的 press_key 不支持 Cmd+V，退化为在 UI 树中找输入框直接设值
            # 先尝试找活跃输入框
            try:
                # wda 的 set_value 直接往当前焦点输入
                self._client.send_keys(text)
                return True
            except Exception:
                # 降级: 用 set_clipboard + 键盘快捷键
                try:
                    self._client.set_clipboard(text)
                    # 模拟粘贴需要走 CGEvent 或 UIA2
                    # 这里简单返回 True，让调用方处理后续
                    return True
                except Exception:
                    return False
        except Exception as e:
            logger.error("iOS 输入文字失败: %s", e)
            return False

    def press_enter(self):
        """iOS 发送消息：点击「发送」或「send」按钮"""
        if not self._client:
            return
        for btn_name in ["发送", "send"]:
            try:
                e = self._client(name=btn_name)
                if e.exists:
                    e.click()
                    logger.info("iOS press_enter: 点击「%s」按钮成功", btn_name)
                    return
            except Exception:
                pass
        logger.warning("iOS press_enter: 未找到「发送/send」按钮")

    def press_back(self):
        """iOS 没有实体返回键，点击屏幕 2/3 高度处收起键盘/弹窗"""
        if not self._client:
            return
        try:
            w = self._client.window_size().width
            h = self._client.window_size().height
            # 点击屏幕中央、2/3 高度处
            self._client.tap(w // 2, int(h * 2 / 3))
        except Exception as e:
            logger.debug("iOS press_back 手势失败: %s", e)

    def find_element(self, text: str) -> Optional[str]:
        """通过 WDA 的 UI 树查找文字元素，返回坐标字符串 'x,y'"""
        if not self._client:
            return None
        try:
            e = self._client(name=text)
            if e.exists:
                b = e.bounds
                cx = b.x + b.width // 2
                cy = b.y + b.height // 2
                return f"{cx},{cy}"
        except Exception:
            pass
        # 降级: label 属性查找
        try:
            e = self._client(label=text)
            if e.exists:
                b = e.bounds
                cx = b.x + b.width // 2
                cy = b.y + b.height // 2
                return f"{cx},{cy}"
        except Exception:
            pass
        return None

    def click_element(self, element_id: str) -> bool:
        """点击坐标字符串 'x,y'"""
        if element_id and "," in element_id:
            x, y = element_id.split(",")
            self.tap(int(x), int(y))
            return True
        return False

    def find_and_click(self, text: str) -> bool:
        if not self._client:
            return False
        try:
            e = self._client(name=text)
            if e.exists:
                e.click()
                return True
        except Exception:
            pass
        return False

    def find_and_click_dynamic(self, keyword_or_list) -> bool:
        """级联查找：依次尝试每个关键词"""
        keywords = keyword_or_list if isinstance(keyword_or_list, list) else [keyword_or_list]
        for kw in keywords:
            if self.find_and_click(kw):
                return True
        return False

    def get_clipboard(self) -> str:
        """读取系统剪贴板"""
        try:
            import subprocess
            result = subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=3)
            return result.stdout
        except Exception:
            return ""

    def get_current_activity(self) -> str:
        return "com.apple.springboard"

    def cleanup(self):
        self.stop_audio_recording()
        self._client = None

    # ─── 音频录制（替代 scrcpy，使用 VAD 按语音边界切分）───

    def start_audio_recording(self, chunk_seconds: int = 5, output_dir: str = "/tmp/ios_audio_chunks"):
        """开启 USB 音频录制守护线程（使用 VAD 按语音边界切分）"""
        device_name = check_iphone_audio_device()
        if not device_name:
            logger.error("❌ 未找到 iPhone 音频设备，请在「音频 MIDI 设置」中启用")
            return False

        import pyaudio
        import wave
        import numpy as np
        import threading

        self._is_recording = True
        self._pa = pyaudio.PyAudio()

        # 找到设备索号
        device_index = None
        info = self._pa.get_host_api_info_by_index(0)
        for i in range(info.get("deviceCount")):
            dev = self._pa.get_device_info_by_host_api_device_index(0, i)
            if device_name in dev.get("name", ""):
                device_index = i
                break

        if device_index is None:
            logger.error("❌ 音频设备索引丢失")
            return False

        os.makedirs(output_dir, exist_ok=True)

        # 尝试用设备实际采样率，兜底 44100
        try:
            dev_info = self._pa.get_device_info_by_index(device_index)
            RATE = int(dev_info.get('defaultSampleRate', 44100))
        except Exception:
            RATE = 44100

        logger.info("🎧 iOS 音频录制已启动 (设备: %s, %dHz, VAD模式)", device_name, RATE)

        # 动态导入 VAD（避免顶层依赖）
        try:
            from core.vad import VADTrigger, convert_audio_format
        except ImportError:
            logger.error("❌ VAD 模块导入失败，请确保 core/vad.py 存在")
            return False

        # 文件编号和锁
        counter = [0]  # 用列表包装以便在闭包中修改
        counter_lock = threading.Lock()

        def on_speech_end(audio_16k: np.ndarray):
            """VAD 检测到说完一句话后的回调"""
            with counter_lock:
                idx = counter[0]
                counter[0] += 1

            # 保存为 wav 文件（16kHz 单声道，兼容现有 web/app.py 逻辑）
            path = f"{output_dir}/chunk_{idx}.wav"
            try:
                with wave.open(path, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)  # 16bit
                    wf.setframerate(16000)
                    # float32 [-1, 1] -> int16 [-32768, 32767]
                    audio_int16 = (audio_16k * 32767).astype(np.int16)
                    wf.writeframes(audio_int16.tobytes())
                logger.info("🎤 语音片段已保存: %s (%.1fs)", path, len(audio_16k) / 16000)
            except Exception as e:
                logger.error("保存语音片段失败: %s", e)

        # 启动 VAD 触发器
        vad_trigger = VADTrigger(
            on_speech_end=on_speech_end,
            threshold=0.5,        # 语音概率阈值
            min_speech_ms=300,    # 最小语音 300ms（过滤噪音）
            min_silence_ms=500,   # 静音 500ms 判定说完
            padding_ms=200,       # 前后各 200ms padding
            sample_rate=16000
        )
        vad_trigger.start()

        def record_loop():
            CHUNK = 1024  # PyAudio 每次读取的样本数
            FORMAT = pyaudio.paInt16
            CHANNELS = 2  # iPhone 通常是双声道

            # PyAudio chunk duration: 1024 / 44100 ≈ 23ms
            # 我们希望每 32ms 送入 VAD 一次（VAD 的 CHUNK_SIZE = 512 @ 16kHz）

            # 计算降采样和转换需要的参数
            src_rate = RATE
            src_channels = CHANNELS

            try:
                stream = self._pa.open(
                    format=FORMAT, channels=CHANNELS, rate=RATE,
                    input=True, input_device_index=device_index,
                    frames_per_buffer=CHUNK
                )

                # 每 32ms 的样本数（相对于原始采样率）
                chunk_samples_original = int(src_rate * 0.032)  # 约 1411 @ 44100

                while self._is_recording:
                    # 读取约 32ms 的音频
                    try:
                        data = stream.read(CHUNK, exception_on_overflow=False)
                    except Exception:
                        continue

                    # 转换为 numpy
                    audio_original = np.frombuffer(data, dtype=np.int16)

                    # 转换格式：原始采样率 -> 16kHz，双声道 -> 单声道，int16 -> float32
                    audio_16k = convert_audio_format(
                        audio_original,
                        from_rate=src_rate,
                        from_channels=src_channels,
                        to_rate=16000,
                        to_channels=1
                    )

                    # 送入 VAD
                    vad_trigger.feed(audio_16k)

                stream.stop_stream()
                stream.close()
            except Exception as e:
                logger.error("iOS 音频录制异常: %s", e)
            finally:
                vad_trigger.stop()

        self._audio_thread = __import__("threading").Thread(target=record_loop, daemon=True)
        self._audio_thread.start()
        return True

    def stop_audio_recording(self):
        self._is_recording = False
        if self._audio_thread:
            self._audio_thread.join(timeout=3)
        if hasattr(self, "_pa") and self._pa:
            self._pa.terminate()

    # ─── OCR（用 Vision Framework 替代 EasyOCR，如果可用）───

    def ocr_with_vision(self) -> list:
        """使用 Apple Vision Framework 做屏幕 OCR（仅 macOS）"""
        try:
            import Vision
            img = self.screenshot()
            if not img:
                return []

            # DEBUG: 保存截图到 /tmp/ios_debug_screenshot.png
            try:
                img.save("/tmp/ios_debug_screenshot.png")
            except Exception:
                pass

            buf = BytesIO()
            img.save(buf, format="PNG")
            image_data = buf.getvalue()

            results = []
            handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(image_data, None)
            request = Vision.VNRecognizeTextRequest.alloc().initWithCompletionHandler_(
                lambda req, err: results.extend(self._parse_vision_results(req, err, img.size))
            )
            request.setRecognitionLanguages_(["zh-Hans", "zh-Hant", "en-US"])
            request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
            request.setUsesLanguageCorrection_(True)
            handler.performRequests_error_([request], None)
            return results
        except ImportError:
            return []
        except Exception as e:
            logger.debug("Vision OCR 失败: %s", e)
            return []

    @staticmethod
    def _parse_vision_results(request, error, img_size):
        if error:
            return []
        results = []
        w, h = img_size
        for obs in request.results() or []:
            top = obs.topCandidates_(1)
            if not top:
                continue
            bbox = obs.boundingBox()
            x = int(bbox.origin.x * w)
            y = int((1.0 - bbox.origin.y - bbox.size.height) * h)
            rw = int(bbox.size.width * w)
            rh = int(bbox.size.height * h)
            results.append({
                "text": top[0].string(),
                "x": x, "y": y, "w": rw, "h": rh,
                "center_x": x + rw // 2,
                "center_y": y + rh // 2,
            })
        return results
