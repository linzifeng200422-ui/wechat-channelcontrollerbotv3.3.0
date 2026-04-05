import logging
import queue
import re
import threading
import time
import subprocess
import io
import wave
import json
import struct
from pathlib import Path
import os
import numpy as np

# EmotionText 已移除（v3.0.0），不再需要情绪标签包装
EmotionText = None

# DashScope Paraformer 文件识别 API（通过 CF Worker 中转）
_DASHSCOPE_ASR_URL = "https://dashscope.aliyuncs.com/api/v1/services/audio/asr/transcription"

try:
    import sounddevice as sd
except ImportError:
    sd = None

try:
    from funasr import AutoModel
except ImportError:
    AutoModel = None

logger = logging.getLogger(__name__)

class AudioListener:
    """
    语音流式识别基座 (双引擎架构)
    引擎 1: Scrcpy (首选) - 无需物理声卡/虚拟声卡，通过 ADB 直接拉取安卓底层音频流 (PCM)
    引擎 2: Sounddevice (兜底) - 依赖 BlackHole 等虚拟声卡或麦克风
    """

    def __init__(self, device_name: str = "BlackHole", sample_rate: int = 16000,
                 chunk_size: "list | None" = None, force_engine: "str | None" = None,
                 device_serial: "str | None" = None, asr_engine: str = "cloud",
                 app_config=None):
        from typing import Any
        self.device_name = device_name
        self.sample_rate = sample_rate
        self.chunk_size = chunk_size if chunk_size is not None else [5, 10, 5]
        self.device_serial = device_serial
        self.is_running = False
        # ASR 引擎类型
        self.asr_engine = asr_engine
        self.app_config = app_config

        self.audio_queue: Any = queue.Queue()
        self.model: Any = None

        # 线程与进程句柄
        self.process_thread: Any = None
        self.capture_thread: Any = None
        self.scrcpy_proc: Any = None
        self.stream: Any = None
        self.callback: Any = None
        self._wasapi_recorder: Any = None
        self._sck_restart_delay: int = 1
        self._scrcpy_restart_delay: int = 1
        self._rms_ticker: int = 0

        # ====== 情绪副通道已弃用 ======

        self.engine = self._determine_engine(force_engine)

    # ScreenCaptureKit 二进制路径：优先使用预编译 Universal Binary，回退到 swift build 产物
    _SCK_BINARY = (
        Path(__file__).resolve().parent.parent / "tools" / "systemAudioDump" / "bin" / "SystemAudioDump"
        if (Path(__file__).resolve().parent.parent / "tools" / "systemAudioDump" / "bin" / "SystemAudioDump").exists()
        else Path(__file__).resolve().parent.parent / "tools" / "systemAudioDump" / ".build" / "arm64-apple-macosx" / "release" / "SystemAudioDump"
    )

    def _is_physical_device(self) -> bool:
        """判断当前连接的 ADB 设备是否为实体手机（非模拟器）
        
        模拟器通常以 IP:端口 形式连接 (如 127.0.0.1:16384)
        实体手机通常以序列号形式连接 (如 R5CW22R0Y7V)
        """
        if not self.device_serial:
            return False
        # 模拟器的典型设备地址格式：127.0.0.1:xxxxx / localhost:xxxxx / emulator-xxxx
        serial = self.device_serial.lower()
        emulator_patterns = ["127.0.0.1", "localhost", "emulator-", "10.0.2."]
        return not any(p in serial for p in emulator_patterns)

    def _determine_engine(self, force_engine: str) -> str:
        """自动检测环境并选择最佳的音频采集引擎
        
        macOS + 实体手机场景强制走 SCK：
        微信视频号直播会通过 FLAG_SECURE 封锁 scrcpy 的所有音频源 (mic/output/playback)。
        SCK (ScreenCaptureKit) 从 Mac 系统层面采集音频，完全绕过手机端限制。
        """
        import platform
        if force_engine in ["scrcpy", "sounddevice", "sck", "wasapi", "pyaudio"]:
            logger.info("强制指定音频采集引擎: %s", force_engine)
            return force_engine

        is_mac = platform.system() == "Darwin"
        is_phone = self._is_physical_device()

        # 【核心策略】macOS + 实体手机 → 强制 SCK
        # 原因：微信 FLAG_SECURE 会屏蔽 scrcpy 所有音频源，只有 SCK 能绕过
        if is_mac and is_phone and self._SCK_BINARY.exists():
            logger.info("macOS + 实体手机(%s) → 自动选中 sck 引擎 (绕过微信 FLAG_SECURE 音频保护)",
                        self.device_serial)
            return "sck"

        # 1. 检查 sounddevice 是否有可用输入设备
        has_input = False
        if sd is not None:
            try:
                for dev in sd.query_devices():
                    if dev['max_input_channels'] > 0:
                        has_input = True
                        break
            except Exception:
                pass

        # 2. 如果有输入设备且指定了声卡名，走 sounddevice
        if has_input:
            _SD_DEVICE_KEYWORDS = ["blackhole", "usb audio", "mac", "soundflower", "loopback"]
            if any(kw in self.device_name.lower() for kw in _SD_DEVICE_KEYWORDS):
                logger.info("检测到声卡设备名 '%s'，使用 sounddevice 引擎", self.device_name)
                return "sounddevice"

        # 3. macOS 下只要二进制存在，就不限制仅真机可用
        # 让 MuMu/模拟器直接走 SCK 提取 Mac 混音（这是唯一能稳定获得包含模拟器内放声音的无痛方式）
        if self._SCK_BINARY.exists() and is_mac:
            logger.info("macOS 环境 -> 选中 sck 引擎 (ScreenCaptureKit 抓取系统混音，包括拟真机/Mumu声音)")
            return "sck"

        # 4. Windows: 优先用 WASAPI Loopback（无需麦克风，直接抓系统音频）
        if platform.system() == "Windows":
            try:
                import soundcard  # noqa: F401
                logger.info("Windows + soundcard 库可用 -> 选中 wasapi 引擎 (WASAPI Loopback)")
                return "wasapi"
            except ImportError:
                logger.warning("Windows 下未安装 soundcard，无法使用 WASAPI 引擎 (pip install soundcard)")

        # 5. 尝试 scrcpy（适用于实体安卓机，如果是 Mumu 则禁止使用，因为其 PCM 管道完全没有数据并会导致 Code 44）
        if is_phone:
            try:
                res = subprocess.run(["scrcpy", "--version"], capture_output=True, text=True, timeout=2)
                if "scrcpy" in res.stdout:
                    logger.info("检测到 scrcpy 可用 -> 选中 scrcpy 引擎")
                    return "scrcpy"
            except Exception:
                pass

        # 6. 兜底 sounddevice
        logger.warning("退化为 sounddevice 引擎。")
        return "sounddevice"

    @classmethod
    def create_for_computer_audio(cls, **kwargs):
        """监听电脑内部声音（BlackHole 虚拟声卡），强制 sounddevice 引擎"""
        # MuMu 等模拟器不支持 scrcpy 音频录制（PCM数据流为空），必须用 sounddevice
        kwargs.setdefault("force_engine", "sounddevice")
        return cls(device_name="BlackHole", **kwargs)

    @classmethod
    def create_for_phone_audio(cls, capture_card_name="USB Audio", **kwargs):
        """监听外界手机的声音（采集卡），强制 sounddevice 引擎"""
        kwargs.setdefault("force_engine", "sounddevice")
        return cls(device_name=capture_card_name, **kwargs)

    @classmethod
    def create_for_microphone(cls, **kwargs):
        """监听物理麦克风"""
        kwargs.setdefault("force_engine", "sounddevice")
        return cls(device_name="Mac", **kwargs)

    @staticmethod
    def list_audio_devices():
        if sd is None:
            logger.error("未找到 sounddevice 库。")
            return
        logger.info("=== 系统可用音频输入设备 ===")
        devices = sd.query_devices()
        for idx, dev in enumerate(devices):
            if dev['max_input_channels'] > 0:
                logger.info(f"[{idx}] {dev['name']} (声道数: {dev['max_input_channels']})")
        logger.info("============================")

    def _init_asr_model(self):
        """懒加载 FunASR paraformer-zh 离线模型"""
        if self.model is not None:
            return
        if AutoModel is None:
            logger.error("未找到 funasr 库，请安装: pip install funasr")
            return
        logger.info("加载 FunASR paraformer-zh 离线模型...")
        try:
            self.model = AutoModel(
                model="paraformer-zh",
                vad_model="fsmn-vad",
                punc_model="ct-punc",
                log_level="ERROR",
                disable_update=True
            )
            logger.info("✅ FunASR 离线模型加载完成！")
        except Exception as e:
            logger.error("FunASR 加载失败: %s", e, exc_info=True)

    # (情绪模型与线程已移除)

    # ==========================================
    # 核心推断消费者 (共享)
    # ==========================================
    def _process_audio_thread_local(self):
        """本地引擎：每 3 秒积累一批 PCM，调 FunASR paraformer-zh 离线识别一次"""
        logger.info("语音推断线程已启动 (FunASR 离线批次模式)。")

        BATCH_SECONDS = 3.0
        buffer: list = []
        last_flush = time.time()

        while self.is_running:
            try:
                chunk = self.audio_queue.get(timeout=0.5)
                buffer.append(chunk)

            except queue.Empty:
                pass

            if time.time() - last_flush >= BATCH_SECONDS and buffer:
                audio_block = np.concatenate(buffer)
                buffer = []
                last_flush = time.time()

                # 过滤静音：RMS < 0.005 跳过
                rms = float(np.sqrt(np.mean(audio_block ** 2)))
                if rms < 0.005:
                    logger.debug("静音 (RMS=%.4f)，跳过", rms)
                    continue

                if self.model is None:
                    logger.warning("FunASR 模型未加载，跳过本次推断")
                    continue

                try:
                    logger.debug("推断 %.1fs 音频 RMS=%.4f", len(audio_block)/16000, rms)
                    res = self.model.generate(
                        input=audio_block,
                        batch_size_s=60,
                        disable_pbar=True
                    )
                    if res and len(res) > 0:
                        text = res[0].get("text", "").strip()
                        if text:
                            logger.info("[FunASR识别]: %s", text)
                            if self.callback:
                                self.callback(text)
                except Exception as e:
                    logger.error("FunASR 推断出错: %s", e, exc_info=True)

        logger.info("推断线程已退出。")

    def _pcm_to_wav_bytes(self, audio_block: np.ndarray) -> bytes:
        """将 float32 PCM 数组转换为 16-bit WAV 字节流（内存中）"""
        # float32 [-1,1] -> int16 [-32768,32767]
        int16_data = (audio_block * 32767).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)  # 16-bit
            wf.setframerate(self.sample_rate)
            wf.writeframes(int16_data.tobytes())
        return buf.getvalue()

    def _process_audio_thread_cloud(self):
        """
        云端引擎：小米 MiMo Omni 批量识别模式

        音频 chunk 积累到一定量后批量发送，避免 API 调用过于频繁。
        支持 OpenAI 兼容格式的音频识别 API。
        """
        logger.info("语音推断线程已启动 (小米 MiMo Omni 批量模式)。")

        # 小米 API 配置
        asr_key = self.app_config.ASR_API_KEY if self.app_config else os.getenv("ASR_API_KEY", "")
        if not asr_key:
            logger.error("未配置 ASR_API_KEY，降级到本地 FunASR...")
            self._init_asr_model()
            if self.model is not None:
                self._process_audio_thread_local()
            return

        logger.info("小米 MiMo ASR Key 已配置 (前6位: %s...)", asr_key[:6] if asr_key else "空")

        # OpenAI 兼容客户端
        try:
            from openai import OpenAI
        except ImportError:
            logger.error("未安装 openai SDK，请运行: pip install openai")
            self._init_asr_model()
            if self.model is not None:
                self._process_audio_thread_local()
            return

        client = OpenAI(
            api_key=asr_key,
            base_url="https://token-plan-cn.xiaomimimo.com/v1"
        )

        # 批次参数
        BATCH_SECONDS = 3.0  # 每 3 秒音频发送一次识别
        buffer: list = []
        last_send = time.time()
        _cloud_failures = 0
        MAX_FAILURES = 5

        while self.is_running:
            try:
                chunk = self.audio_queue.get(timeout=0.5)
                buffer.append(chunk)
            except queue.Empty:
                pass

            # 检查是否需要发送批次
            elapsed = time.time() - last_send
            if elapsed >= BATCH_SECONDS and buffer:
                audio_block = np.concatenate(buffer)
                buffer = []
                last_send = time.time()

                # 过滤静音：RMS < 0.005 跳过
                rms = float(np.sqrt(np.mean(audio_block ** 2)))
                if rms < 0.005:
                    logger.debug("静音 (RMS=%.4f)，跳过识别", rms)
                    continue

                # 转换为 WAV 格式（base64 编码）
                import base64
                wav_bytes = self._pcm_to_wav_bytes(audio_block)
                audio_b64 = base64.b64encode(wav_bytes).decode('utf-8')
                # 添加 MIME 前缀（官方要求格式）
                audio_data = f"data:audio/wav;base64,{audio_b64}"

                # 调用小米 API（按官方示例格式）
                try:
                    completion = client.chat.completions.create(
                        model="mimo-v2-omni",
                        messages=[
                            {
                                "role": "system",
                                "content": "You are MiMo, an AI assistant developed by Xiaomi. Today is date: Tuesday, December 16, 2025."
                            },
                            {
                                "role": "user",
                                "content": [
                                    {
                                        "type": "input_audio",
                                        "input_audio": {
                                            "data": audio_data
                                        }
                                    },
                                    {
                                        "type": "text",
                                        "text": "please describe the content of the audio"
                                    }
                                ]
                            }
                        ],
                        max_completion_tokens=256
                    )

                    _cloud_failures = 0  # 成功后重置失败计数
                    # MiMo 返回内容可能在 reasoning_content 或 content 字段
                    msg = completion.choices[0].message
                    response_text = (msg.reasoning_content or msg.content or "").strip()
                    if response_text and self.callback:
                        logger.info("[Cloud ASR]: %s", response_text)
                        self.callback(response_text)

                except Exception as e:
                    _cloud_failures += 1
                    logger.warning("小米 ASR 调用失败 (%d/%d): %s", _cloud_failures, MAX_FAILURES, str(e)[:100])
                    if _cloud_failures >= MAX_FAILURES:
                        logger.error("云端 ASR 连续失败 %d 次，降级到本地 FunASR...", MAX_FAILURES)
                        self._init_asr_model()
                        if self.model is not None:
                            self._process_audio_thread_local()
                        return

        logger.info("云端推断线程已退出。")


    # ==========================================
    # 引擎 1: SCRCPY (内录直转管道)
    # ==========================================
    @staticmethod
    def _auto_detect_device() -> str:
        """通过 adb devices 自动提取首个在线设备地址（复用 ADBController 的逻辑）"""
        try:
            result = subprocess.run(["adb", "devices"], capture_output=True, timeout=5, text=True)
            for line in result.stdout.strip().split('\n')[1:]:
                parts = line.strip().split()
                if len(parts) == 2 and parts[1] == 'device':
                    logger.info("自动检测到 ADB 设备: %s", parts[0])
                    return parts[0]
        except Exception as e:
            logger.warning("自动检测 ADB 设备失败: %s", e)
        return None

    def _start_scrcpy_capture(self):
        """
        无需声卡，通过 scrcpy 拉取安卓设备内部音频（需要 Android 11+）

        输出格式：WAV 容器（raw PCM，48000Hz 16bit 双声道）
        管道方式：scrcpy --record=- --record-format=wav -> stdout -> Python 流式读取
        """
        # 自动检测设备地址（如果没有手动指定）
        if not self.device_serial:
            self.device_serial = self._auto_detect_device()
            if not self.device_serial:
                logger.error("未检测到任何 ADB 在线设备，scrcpy 引擎无法启动")
                self.is_running = False
                return

        cmd = [
            "scrcpy",
            "-s", self.device_serial,   # 指定目标设备（支持多设备/自动检测）
            "--no-video",              # 只要音频，不要视频
            "--no-playback",           # 不在本机播放（静默采集）
            # 支持通过 .env 配置切换 (默认为 output, 真机推荐用 mic 解决静音问题)
            f"--audio-source={os.environ.get('SCRCPY_AUDIO_SOURCE', 'mic')}",
            "--audio-codec=raw",       # 裸 PCM，不压缩，延迟最低
            "--record=-",              # 录制到 stdout (- 表示 pipe)
            "--record-format=wav",     # 容器格式 wav，供 Python 解析 header
        ]

        logger.info("Scrcpy 命令: %s", " ".join(cmd))

        def _read_stdout():
            # scrcpy raw PCM 规格: 48000Hz, 16-bit, Stereo
            # 每次读取 0.1s = 4800 帧 = 4800 * 2ch * 2bytes = 19200 bytes
            CHUNK = 19200
            # WAV 标准 header = 44 bytes，必须先跳过，否则把 header 当 PCM 处理会产生爆音
            WAV_HEADER_SIZE = 44

            while self.is_running:
                if self.scrcpy_proc is None or self.scrcpy_proc.poll() is not None:
                    try:
                        logger.info("(重)启动 Scrcpy 进程...")
                        self.scrcpy_proc = subprocess.Popen(
                            cmd,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                        )
                        logger.info("Scrcpy 进程已启动 (PID=%d)", self.scrcpy_proc.pid)
                    except FileNotFoundError:
                        logger.error("找不到 scrcpy 命令，请先执行: brew install scrcpy")
                        self.is_running = False
                        break
                    except Exception as e:
                        logger.error("无法启动 Scrcpy: %s", e)
                        time.sleep(2)
                        continue

                # 等待 scrcpy server 启动（通常需要 1-2 秒推流才开始输出数据）
                header = b""
                while len(header) < WAV_HEADER_SIZE and self.is_running and self.scrcpy_proc.poll() is None:
                    chunk = self.scrcpy_proc.stdout.read(WAV_HEADER_SIZE - len(header))
                    if not chunk:
                        break
                    header += chunk

                if len(header) < WAV_HEADER_SIZE:
                    # 读到的 header 不完整，打印 stderr 帮助排错
                    err_msg = self.scrcpy_proc.stderr.read(500).decode(errors="replace")
                    logger.error("Scrcpy 管道未能收到完整 WAV header (仅 %d bytes)。scrcpy stderr: %s",
                                 len(header), err_msg[:300])
                    time.sleep(2)
                    continue

                residue = b""
                logger.info("Scrcpy WAV header 已跳过，开始流式读取 PCM 数据...")

                while self.is_running and self.scrcpy_proc.poll() is None:
                    try:
                        raw_data = self.scrcpy_proc.stdout.read(CHUNK)
                        if not raw_data:
                            break

                        raw_data = residue + raw_data
                        # 1. 字节流 -> int16 double channel
                        safe_len = (len(raw_data) // 4) * 4
                        if safe_len == 0:
                            residue = raw_data
                            continue
                        
                        residue = raw_data[safe_len:]
                        pcm_array = np.frombuffer(raw_data[:safe_len], dtype=np.int16).reshape(-1, 2)

                        # 2. 双声道合并为单声道（平均）
                        mono = pcm_array.mean(axis=1)

                        # 3. 降采样: 48000Hz -> 16000Hz（步长取 3）
                        resampled = mono[::3]

                        # 4. float32 归一化 [-1.0, 1.0]
                        float_data = (resampled / 32768.0).astype(np.float32)

                        self.audio_queue.put(float_data)
                    except Exception as e:
                        logger.error("Scrcpy 流读取异常: %s", e)
                        break

                # 打印 stderr 有助于诊断 scrcpy 为何退出
                try:
                    if self.scrcpy_proc:
                        err = self.scrcpy_proc.stderr.read(1000).decode(errors="replace")
                        if err.strip():
                            logger.warning("Scrcpy 退出 stderr: %s", err[:300])
                except Exception:
                    pass

                if self.is_running:
                    if not hasattr(self, '_scrcpy_restart_delay'):
                        self._scrcpy_restart_delay = 1
                    logger.info("Scrcpy 进程已退出，%d 秒后自动重启...", self._scrcpy_restart_delay)
                    time.sleep(self._scrcpy_restart_delay)
                    self._scrcpy_restart_delay = min(self._scrcpy_restart_delay * 2, 30)

            logger.info("Scrcpy 管道读取线程结束。")

        self.capture_thread = threading.Thread(target=_read_stdout, daemon=True, name="Scrcpy-Audio")
        self.capture_thread.start()


    # ==========================================
    # 引擎 2: SOUNDDEVICE (依赖物理/虚拟声卡)
    # ==========================================
    def _find_sd_device_id(self) -> int:
        if sd is None: return None
        devices = sd.query_devices()
        for idx, dev in enumerate(devices):
            if self.device_name.lower() in dev['name'].lower() and dev['max_input_channels'] > 0:
                logger.info(f"声卡模式命中: {idx} - {dev['name']}")
                return idx
        return None

    def _audio_callback(self, indata, frames, time_info, status):
        # sounddevice 提供的数据已经是 dtype='float32', samplerate=16000 的单声道
        if status:
            pass # 屏蔽底层 underflow 警告
        self.audio_queue.put(indata.copy().flatten())

    def _start_sd_capture(self):
        """启动 sounddevice 采集，带自动降级：指定设备 → 遍历可用设备 → 系统默认"""
        if sd is None:
            logger.error("未安装 sounddevice 库，无法使用声卡采集！")
            self.is_running = False
            return

        block_size = int(self.sample_rate * 0.6)

        # 1. 尝试指定设备名
        dev_id = self._find_sd_device_id()
        if dev_id is not None:
            logger.info("使用指定音频设备: %s (id=%d)", self.device_name, dev_id)
        else:
            # 2. 遍历所有输入设备，找第一个能用的
            logger.warning("未找到 '%s'，自动扫描可用输入设备...", self.device_name)
            devices = sd.query_devices()
            for idx, dev in enumerate(devices):
                if dev['max_input_channels'] > 0:
                    logger.info("  可用: [%d] %s (声道: %d)", idx, dev['name'], dev['max_input_channels'])
            # 优先找 BlackHole/Soundflower 等虚拟声卡，其次用 Mac 麦克风
            for keyword in ["blackhole", "soundflower", "loopback", "macbook", "mac"]:
                for idx, dev in enumerate(devices):
                    if keyword in dev['name'].lower() and dev['max_input_channels'] > 0:
                        dev_id = idx
                        logger.info("自动降级选中: [%d] %s", idx, dev['name'])
                        break
                if dev_id is not None:
                    break
            if dev_id is None:
                logger.warning("未找到已知设备，使用系统默认输入设备")

        try:
            self.stream = sd.InputStream(
                device=dev_id,
                channels=1,
                samplerate=self.sample_rate,
                dtype='float32',
                blocksize=block_size,
                callback=self._audio_callback
            )
            self.stream.start()
            # 打印实际使用的设备信息
            actual = sd.query_devices(dev_id if dev_id is not None else sd.default.device[0])
            logger.info("✅ 音频采集已启动: %s (采样率=%dHz)", actual['name'], self.sample_rate)
        except Exception as e:
            logger.error("无法打开音频设备: %s", e)
            # 最后兜底：不指定设备，用系统绝对默认
            try:
                logger.info("尝试系统绝对默认设备...")
                self.stream = sd.InputStream(
                    channels=1,
                    samplerate=self.sample_rate,
                    dtype='float32',
                    blocksize=block_size,
                    callback=self._audio_callback
                )
                self.stream.start()
                logger.info("✅ 音频采集已启动（系统默认设备）")
            except Exception as e2:
                logger.error("所有音频设备均不可用: %s", e2)
                self.is_running = False


    # ==========================================
    # 引擎 3: ScreenCaptureKit (macOS 系统音频直采，无需声卡/麦克风)
    # ==========================================
    def _start_sck_capture(self):
        """通过 SystemAudioDump 二进制采集 macOS 系统音频，输出 raw PCM 到 stdout"""
        bin_path = str(self._SCK_BINARY)
        if not Path(bin_path).exists():
            logger.error("SystemAudioDump 二进制不存在: %s", bin_path)
            self.is_running = False
            return

        logger.info("启动 ScreenCaptureKit 引擎 (SystemAudioDump)...")
        try:
            self.scrcpy_proc = subprocess.Popen(
                [bin_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            logger.info("SystemAudioDump 进程已启动 (PID=%d)", self.scrcpy_proc.pid)
        except Exception as e:
            logger.error("无法启动 SystemAudioDump: %s", e)
            self.is_running = False
            return

        def _read_sck_stdout():
            # SystemAudioDump 输出: 24kHz, 16-bit signed int, Stereo (interleaved, little-endian)
            # 每次读 0.1s = 2400 帧 * 2ch * 2bytes = 9600 bytes
            CHUNK = 9600
            # 外层循环：SCK 进程退出后自动重启，保持持续采集
            while self.is_running:
                # 确保进程在运行
                if self.scrcpy_proc is None or self.scrcpy_proc.poll() is not None:
                    try:
                        logger.info("(重)启动 SystemAudioDump 进程...")
                        self.scrcpy_proc = subprocess.Popen(
                            [bin_path],
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                        )
                        logger.info("SystemAudioDump 进程已启动 (PID=%d)", self.scrcpy_proc.pid)
                    except Exception as e:
                        logger.error("无法启动 SystemAudioDump: %s", e)
                        time.sleep(2)
                        continue

                residue = b""
                # 内层循环：持续读取管道数据
                while self.is_running and self.scrcpy_proc.poll() is None:
                    try:
                        raw_data = self.scrcpy_proc.stdout.read(CHUNK)
                        if not raw_data:
                            break
                        
                        raw_data = residue + raw_data
                        # 1. 字节流 → int16 双声道
                        safe_len = (len(raw_data) // 4) * 4
                        if safe_len == 0:
                            residue = raw_data
                            continue
                        
                        residue = raw_data[safe_len:]
                        pcm_array = np.frombuffer(raw_data[:safe_len], dtype=np.int16).reshape(-1, 2)
                        # 2. 双声道 → 单声道
                        mono = pcm_array.mean(axis=1)
                        # 3. 降采样: 24kHz → 16kHz（用 numpy 线性插值）
                        n_out = int(len(mono) * 16000 / 24000)
                        if n_out == 0:
                            continue
                        x_old = np.linspace(0, 1, len(mono))
                        x_new = np.linspace(0, 1, n_out)
                        resampled = np.interp(x_new, x_old, mono)
                        # 4. float32 归一化
                        float_data = (resampled / 32768.0).astype(np.float32)
                        self.audio_queue.put(float_data)
                    except Exception as e:
                        logger.error("SCK 流读取异常: %s", e)
                        break

                # 进程退出了，读 stderr 然后重启
                if self.scrcpy_proc:
                    try:
                        err = self.scrcpy_proc.stderr.read(1000).decode(errors='replace')
                        if err.strip():
                            logger.info("SystemAudioDump stderr: %s", err[:300])
                    except Exception:
                        pass

                if self.is_running:
                    # 指数退避重启：防止持续崩溃时疯狂刷日志
                    if not hasattr(self, '_sck_restart_delay'):
                        self._sck_restart_delay = 1
                    logger.info("SCK 进程已退出，%d 秒后自动重启...", self._sck_restart_delay)
                    time.sleep(self._sck_restart_delay)
                    self._sck_restart_delay = min(self._sck_restart_delay * 2, 30)

            logger.info("SCK 管道读取线程结束。")

        self.capture_thread = threading.Thread(target=_read_sck_stdout, daemon=True, name="SCK-Audio")
        self.capture_thread.start()


    # ==========================================
    # 统一生命周期管理
    # ==========================================
    def start_listening(self, callback=None):
        self.callback = callback
        self.is_running = True

        # 根据 ASR 引擎选择推断消费者线程
        if self.asr_engine == "cloud":
            logger.info("ASR 引擎: 云端语音识别 API")
            self.process_thread = threading.Thread(
                target=self._process_audio_thread_cloud, daemon=True, name="Cloud-ASR-Inference"
            )
        else:
            logger.info("ASR 引擎: 本地 FunASR (paraformer-zh)")
            self._init_asr_model()
            self.process_thread = threading.Thread(
                target=self._process_audio_thread_local, daemon=True, name="FunASR-Inference"
            )
        self.process_thread.start()

        if self.engine == "scrcpy":
            self._start_scrcpy_capture()
        elif self.engine == "sck":
            self._start_sck_capture()
        elif self.engine == "wasapi":
            self._start_wasapi_capture()
        elif self.engine == "pyaudio":
            self._start_pyaudio_capture()
        else:
            self._start_sd_capture()

        # (原先的 _silence_probe 被移除，因为它本身存在因消费者消费过快导致音频队列必定假定为空的逻辑 Bug)



    def stop_listening(self):
        self.is_running = False
        
        if self.engine in ["scrcpy", "sck"] and self.scrcpy_proc:
            try:
                self.scrcpy_proc.terminate()
            except Exception:
                pass
        elif self.engine == "wasapi" and hasattr(self, '_wasapi_recorder') and self._wasapi_recorder:
            try:
                self._wasapi_recorder.__exit__(None, None, None)
            except Exception:
                pass
        elif self.engine == "pyaudio" and hasattr(self, '_pyaudio_stream') and self._pyaudio_stream:
            try:
                self._pyaudio_stream.stop_stream()
                self._pyaudio_stream.close()
            except Exception:
                pass
            if hasattr(self, '_pyaudio_instance') and self._pyaudio_instance:
                try:
                    self._pyaudio_instance.terminate()
                except Exception:
                    pass
        elif self.engine == "sounddevice" and self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
                
        if self.process_thread:
            self.process_thread.join(timeout=2)
            
        logger.info("语音识别监听已停止。")

    # ==========================================
    # WASAPI Loopback 引擎 (Windows 无麦克风方案)
    # ==========================================
    def _start_wasapi_capture(self):
        """Windows WASAPI Loopback 采集：抓取系统音频输出，无需麦克风

        依赖: pip install soundcard
        原理: 获取默认扬声器的 loopback 设备，直接采集系统播放的所有声音
        """
        try:
            import soundcard as sc
        except ImportError:
            logger.error("未安装 soundcard 库，请运行: pip install soundcard")
            self.is_running = False
            return

        # 获取默认扬声器的回环设备
        speaker = sc.default_speaker()
        if speaker is None:
            logger.error("未检测到音频输出设备")
            self.is_running = False
            return

        logger.info("WASAPI Loopback 绑定扬声器: %s", speaker.name)
        loopback_mic = sc.get_microphone(speaker.id, include_loopback=True)

        # 每次读取 0.1 秒音频（1600 帧 @16kHz）
        BLOCK_FRAMES = 1600

        def _wasapi_read_loop():
            """持续读取 WASAPI loopback 数据并放入队列"""
            try:
                with loopback_mic.recorder(samplerate=self.sample_rate, channels=1) as rec:
                    self._wasapi_recorder = rec
                    logger.info("✅ WASAPI Loopback 采集已启动")
                    while self.is_running:
                        # record() 返回 float64 ndarray (frames, channels)
                        data = rec.record(numframes=BLOCK_FRAMES)
                        mono = data[:, 0].astype(np.float32)
                        self.audio_queue.put(mono)
            except Exception as e:
                logger.error("WASAPI 采集异常: %s", e)
            finally:
                self._wasapi_recorder = None
                logger.info("WASAPI 采集线程结束")

        t = threading.Thread(target=_wasapi_read_loop, daemon=True, name="WASAPI-Capture")
        t.start()


    # ==========================================
    # PyAudio 引擎 (iPhone USB 直录，和基座一样)
    # ==========================================
    def _start_pyaudio_capture(self):
        """通过 PyAudio 直接录制 iPhone USB 音频输入设备
        
        原理：iPhone 通过 USB 数据线连接 Mac 后，会作为一个音频输入设备出现
        这个输入携带的是手机端的音频（包括直播间内放 + 麦克风）
        无需 BlackHole、无需 SCK，零依赖，最稳方案
        """
        try:
            import pyaudio
        except ImportError:
            logger.error("pyaudio 未安装，请运行: pip install pyaudio")
            self.is_running = False
            return

        pa = pyaudio.PyAudio()
        self._pyaudio_instance = pa
        
        # 找 iPhone 设备
        device_index = None
        try:
            info = pa.get_host_api_info_by_index(0)
            numdevices = info.get('deviceCount', 0)
            for i in range(numdevices):
                try:
                    dev_info = pa.get_device_info_by_host_api_device_index(0, i)
                    if dev_info.get('maxInputChannels', 0) > 0:
                        dev_name = dev_info.get('name', '')
                        if 'iphone' in dev_name.lower():
                            device_index = i
                            logger.info("找到 iPhone 音频设备: [%d] %s", i, dev_name)
                            break
                except Exception:
                    continue
        except Exception as e:
            logger.error("枚举音频设备失败: %s", e)
        
        if device_index is None:
            logger.error("未找到 iPhone 音频设备！请确认：")
            logger.error("1. iPhone 已通过 USB 连接 Mac")
            logger.error("2. 已在「音频 MIDI 设置」里启用 iPhone 设备")
            self.is_running = False
            return

        # 获取设备原生采样率
        try:
            dev_info = pa.get_device_info_by_host_api_device_index(0, device_index)
            native_rate = int(dev_info.get('defaultSampleRate', 44100))
            RATE = native_rate if native_rate > 0 else 44100
        except:
            RATE = 44100

        CHANNELS = 2
        FORMAT = pyaudio.paInt16
        CHUNK = 1024

        logger.info("启动 PyAudio 引擎 (iPhone USB 直录)... 采样率=%d, 设备索引=%d", RATE, device_index)

        try:
            stream = pa.open(
                format=FORMAT,
                channels=CHANNELS,
                rate=RATE,
                input=True,
                input_device_index=device_index,
                frames_per_buffer=CHUNK
            )
            self._pyaudio_stream = stream
        except Exception as e:
            logger.error("打开 PyAudio 流失败: %s", e)
            self.is_running = False
            return

        def _read_pyaudio():
            logger.info("PyAudio 采集线程启动 (iPhone → PCM → 16kHz 单声道)")
            while self.is_running:
                try:
                    raw_data = stream.read(CHUNK, exception_on_overflow=False)
                    pcm_array = np.frombuffer(raw_data, dtype=np.int16).reshape(-1, 2)
                    mono = pcm_array.mean(axis=1)
                    if RATE != 16000:
                        n_out = int(len(mono) * 16000 / RATE)
                        if n_out == 0:
                            continue
                        x_old = np.linspace(0, 1, len(mono))
                        x_new = np.linspace(0, 1, n_out)
                        mono = np.interp(x_new, x_old, mono)
                    float_data = (mono / 32768.0).astype(np.float32)
                    self.audio_queue.put(float_data)
                except Exception as e:
                    if self.is_running:
                        logger.error("PyAudio 读取异常: %s", e)
                    break
            logger.info("PyAudio 采集线程退出")

        self.capture_thread = threading.Thread(target=_read_pyaudio, daemon=True, name="PyAudio-Capture")
        self.capture_thread.start()
        logger.info("✅ PyAudio 引擎启动成功 (iPhone USB 直录)")

    @classmethod
    def create_for_iphone_audio(cls, device_serial=None, **kwargs):
        """监听 iPhone USB 音频（和苹果多模态基座一样的方式），强制 pyaudio 引擎"""
        kwargs.setdefault("force_engine", "pyaudio")
        return cls(device_name="iPhone", device_serial=device_serial, **kwargs)

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
    # 测试时可以手动干预 force_engine="scrcpy" 或 "sounddevice"
    listener = AudioListener()
    try:
        listener.start_listening()
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        listener.stop_listening()
