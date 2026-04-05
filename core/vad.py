# -*- coding: utf-8 -*-
"""
Silero VAD (Voice Activity Detection) 模块

功能：检测音频中的语音活动，按语音边界切分音频片段
优势：精度高，自带模型，支持中文语音优化

依赖：torch, torchaudio（已在 requirements.txt 中）
"""

import os
import queue
import threading
import logging
from typing import Callable, Optional

import numpy as np

logger = logging.getLogger("vad")

# VAD 参数
SAMPLE_RATE = 16000
CHUNK_DURATION_MS = 32  # 每个chunk的时长（毫秒）
THRESHOLD = 0.5   # 语音概率阈值
MIN_SPEECH_DURATION_MS = 250      # 最小语音长度
MIN_SILENCE_DURATION_MS = 500     # 静音时长阈值（判断说完）
PADDING_DURATION_MS = 200         # 前后padding


class SileroVAD:
    """
    Silero VAD 检测器（使用 torchaudio 内置模型）

    使用方式：
        vad = SileroVAD()

        # 检测单个音频片段
        is_speech = vad.detect(audio_chunk_16kHz_float32)

    """

    _instance = None
    _model_loaded = False

    def __new__(cls):
        """单例模式，避免重复加载模型"""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if SileroVAD._model_loaded:
            return

        try:
            import torch
            import torchaudio
        except ImportError as e:
            logger.error("❌ 缺少依赖，请安装: pip install torch torchaudio")
            raise ImportError("需要安装 torch 和 torchaudio") from e

        # 加载 Silero VAD 模型（torchaudio 内置）
        logger.info("📥 加载 Silero VAD 模型...")
        try:
            self.model, self.utils = torch.hub.load(
                repo_or_dir='snakers4/silero-vad',
                model='silero_vad',
                trust_repo=True
            )
            self.get_speech_timestamps = self.utils[0]
            logger.info("✅ Silero VAD 模型加载成功")
        except Exception as e:
            logger.error("❌ Silero VAD 模型加载失败: %s", e)
            raise

        SileroVAD._model_loaded = True

    def detect(self, audio: np.ndarray) -> float:
        """
        检测音频片段是否为语音（内部自动分帧为 512 samples）

        Args:
            audio: numpy array, shape (n_samples,), dtype float32, 范围 [-1, 1]
                   必须是 16kHz 采样率

        Returns:
            float: 平均语音概率 [0, 1]
        """
        import torch

        # 确保格式正确
        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        # 分帧为 512 samples 块
        CHUNK_SIZE = 512
        probs = []

        for i in range(0, len(audio), CHUNK_SIZE):
            chunk = audio[i:i + CHUNK_SIZE]
            if len(chunk) < CHUNK_SIZE:
                chunk = np.pad(chunk, (0, CHUNK_SIZE - len(chunk)))

            audio_tensor = torch.from_numpy(chunk).float().unsqueeze(0)

            with torch.no_grad():
                prob = self.model(audio_tensor, SAMPLE_RATE).item()
                probs.append(prob)

        return float(np.mean(probs)) if probs else 0.0

    def get_speech_timestamps(self, audio: np.ndarray) -> list:
        """
        获取音频中的语音片段时间戳

        Args:
            audio: numpy array, shape (n_samples,), dtype float32

        Returns:
            list: 语音片段列表，每个元素包含 start 和 end（样本索引）
        """
        import torch

        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        audio_tensor = torch.from_numpy(audio).float()

        with torch.no_grad():
            speech_timestamps = self.get_speech_timestamps(
                audio_tensor,
                sampling_rate=SAMPLE_RATE,
                threshold=THRESHOLD,
                min_speech_duration_ms=MIN_SPEECH_DURATION_MS,
                min_silence_duration_ms=MIN_SILENCE_DURATION_MS
            )

        return speech_timestamps


class VADTrigger:
    """
    VAD 触发器 - 按语音边界切分音频

    工作流程：
    1. 持续接收小音频块 (32ms)
    2. 送入 VAD 检测是否为语音
    3. 语音结束时（连续静音超过阈值），触发回调

    使用示例：
        trigger = VADTrigger(
            on_speech_end=lambda audio: print(f"检测到语音片段: {len(audio)} samples")
        )
        trigger.start()

        # 发送音频数据
        trigger.feed(audio_chunk)

        # 停止
        trigger.stop()
    """

    def __init__(
        self,
        on_speech_end: Callable[[np.ndarray], None],
        threshold: float = THRESHOLD,
        min_speech_ms: int = MIN_SPEECH_DURATION_MS,
        min_silence_ms: int = MIN_SILENCE_DURATION_MS,
        padding_ms: int = PADDING_DURATION_MS,
        sample_rate: int = SAMPLE_RATE
    ):
        """
        Args:
            on_speech_end: 语音片段结束时的回调，参数为完整音频片段 (16kHz, float32)
            threshold: 语音检测阈值 (0-1)
            min_speech_ms: 最小语音时长（毫秒），小于此值被丢弃
            min_silence_ms: 判定语音结束的静音时长
            padding_ms: 语音片段前后padding
            sample_rate: 采样率
        """
        self.on_speech_end = on_speech_end
        self.threshold = threshold
        self.min_speech_samples = int(sample_rate * min_speech_ms / 1000)
        self.padding_samples = int(sample_rate * padding_ms / 1000)
        self.padding_chunks = self.padding_samples // 512  # 512 samples @ 16kHz = 32ms
        self.min_silence_chunks = int(min_silence_ms / CHUNK_DURATION_MS)
        self.sample_rate = sample_rate

        self.vad = SileroVAD()

        # 状态
        self.buffer: list[np.ndarray] = []  # 当前积累的音频
        self.is_speaking = False
        self.silence_counter = 0
        self.padding_counter = 0

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._audio_queue: queue.Queue = queue.Queue(maxsize=1000)

    def feed(self, audio_chunk: np.ndarray, timeout: float = 1.0):
        """
        输入音频数据（通常是 32ms 的块，512 samples @ 16kHz）

        Args:
            audio_chunk: numpy array, shape (n,), dtype float32 或 int16
            timeout: 队列满时等待秒数，超时则丢弃

        Returns:
            bool: 是否入队成功
        """
        # 转换格式（复制一份，避免引用原数组）
        if audio_chunk.dtype == np.int16:
            audio_chunk = audio_chunk.astype(np.float32) / 32768.0
        else:
            audio_chunk = audio_chunk.astype(np.float32).copy()

        try:
            self._audio_queue.put(audio_chunk, timeout=timeout)
            return True
        except queue.Full:
            logger.warning("⚠️ VAD 队列满，音频块被丢弃")
            return False

    def _process_loop(self):
        """处理循环"""
        logger.info("🎤 VAD 触发器已启动")

        while self._running:
            try:
                chunk = self._audio_queue.get(timeout=0.1)
            except queue.Empty:
                if self.is_speaking:
                    self.silence_counter += 1
                    if self.silence_counter >= self.min_silence_chunks:
                        self._trigger_speech_end()
                continue

            # VAD 检测
            speech_prob = self.vad.detect(chunk)
            is_speech = speech_prob > self.threshold

            if is_speech:
                if not self.is_speaking:
                    self.is_speaking = True
                    logger.debug("🔊 语音开始 (prob=%.2f)", speech_prob)

                self.silence_counter = 0
                self.padding_counter = 0
                self.buffer.append(chunk)

            elif self.is_speaking:
                self.silence_counter += 1

                # padding 期间继续缓冲，不判定结束
                if self.padding_counter < self.padding_chunks:
                    self.padding_counter += 1
                    self.buffer.append(chunk)
                elif self.silence_counter >= self.min_silence_chunks:
                    self._trigger_speech_end()

        logger.info("🎤 VAD 触发器已停止")

    def _trigger_speech_end(self):
        """触发语音片段结束"""
        self.is_speaking = False
        self.silence_counter = 0
        self.padding_counter = 0

        if not self.buffer:
            return

        audio = np.concatenate(self.buffer)
        self.buffer = []

        if len(audio) < self.min_speech_samples:
            logger.debug("🔇 语音太短，已丢弃 (%d samples)", len(audio))
            return

        logger.info("🎤 语音片段结束: %d samples (%.1f秒)", len(audio), len(audio) / self.sample_rate)

        try:
            self.on_speech_end(audio)
        except Exception as e:
            logger.error("VAD 回调异常: %s", e)

    def start(self):
        """启动 VAD 触发器（后台线程）"""
        if self._running:
            return

        self._running = True
        self._thread = threading.Thread(target=self._process_loop, daemon=True)
        self._thread.start()

    def stop(self):
        """停止 VAD 触发器"""
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
            except queue.Empty:
                break

    def get_queue(self) -> queue.Queue:
        """获取音频输入队列"""
        return self._audio_queue


def convert_audio_format(
    audio: np.ndarray,
    from_rate: int,
    from_channels: int,
    to_rate: int = SAMPLE_RATE,
    to_channels: int = 1
) -> np.ndarray:
    """
    转换音频格式

    Args:
        audio: 输入音频数据
        from_rate: 输入采样率
        from_channels: 输入声道数
        to_rate: 输出采样率 (默认 16000)
        to_channels: 输出声道数 (默认 1 单声道)

    Returns:
        转换后的音频 (float32, range [-1, 1])
    """
    # 转 float32
    if audio.dtype == np.int16:
        audio = audio.astype(np.float32) / 32768.0
    elif audio.dtype == np.uint8:
        audio = (audio.astype(np.float32) - 128) / 128.0

    # 降采样（如果需要）
    if from_rate != to_rate:
        try:
            import scipy.signal as signal
            ratio = to_rate / from_rate
            new_length = int(len(audio) * ratio)
            audio = signal.resample(audio, new_length)
        except ImportError:
            step = from_rate // to_rate
            audio = audio[::step]

    # 变单声道（如果需要）
    if from_channels > 1 and to_channels == 1:
        # 对齐到完整帧
        total = (len(audio) // from_channels) * from_channels
        audio = audio[:total].reshape(-1, from_channels).mean(axis=1)

    return audio.astype(np.float32)


# ==========================================
# 简化接口
# ==========================================

_vad_trigger_instance: Optional[VADTrigger] = None


def start_vad(on_speech_end: Callable[[np.ndarray], None]) -> VADTrigger:
    """启动全局 VAD 触发器（简易接口）"""
    global _vad_trigger_instance

    if _vad_trigger_instance is not None:
        _vad_trigger_instance.stop()

    _vad_trigger_instance = VADTrigger(on_speech_end=on_speech_end)
    _vad_trigger_instance.start()
    return _vad_trigger_instance


def feed_audio(audio: np.ndarray):
    """向全局 VAD 触发器输入音频数据"""
    if _vad_trigger_instance is not None:
        _vad_trigger_instance.feed(audio)


def stop_vad():
    """停止全局 VAD 触发器"""
    global _vad_trigger_instance
    if _vad_trigger_instance is not None:
        _vad_trigger_instance.stop()
        _vad_trigger_instance = None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    print("🧪 Silero VAD 测试")
    print("=" * 50)

    # 初始化 VAD
    vad = SileroVAD()
    print("✅ VAD 初始化完成")

    # 测试音频
    test_audio = np.random.randn(16000).astype(np.float32) * 0.1
    print(f"📊 测试音频形状: {test_audio.shape}")

    prob = vad.detect(test_audio)
    print(f"📊 随机噪声语音概率: {prob:.4f}")

    print("✅ 测试通过")
