"""
main.py — 全链路多线程守护核心 v3.0.0
"""
import sys
import os
import time
import queue
import threading
import gc

from utils.logger import setup_logger
from config.settings import AppConfig
from core.device_factory import DeviceController
from core.adb_controller import ADBController  # 保留用于兼容
from core.listener import DanmuListener
from core.responder import Responder
from core.audio_listener import AudioListener
from core.sales_strategy import SalesStrategy, run_strategy_mock
from core.ocr_service import OCRService
# VibeTracker 已移除（情绪系统在 v3.0.0 中移除，此前该系统为死代码，情绪标签始终为 NEUTRAL）

logger = setup_logger(__name__)


def generate_reply_thread(danmu_queue, reply_task_queue, responder, sales_strategy):
    """独立的弹幕回复生成线程，通过结合当时的话术阶段"""
    logger.info("回复生成线程启动...")
    while True:
        try:
            # 阻塞获取弹幕
            username, message = danmu_queue.get(timeout=2.0)
            
            # 实时获取当前销售阶段
            current_stage = sales_strategy.get_current_stage()
            
            # 从配置读取商品信息，供 LLM 生成针对性话术
            product_info = responder.config.PRODUCT_INFO
            reply_text = responder.generate_reply(
                username, 
                message, 
                sales_stage=current_stage, 
                product_info=product_info
            )
            
            if reply_text:
                reply_task_queue.put((reply_text, current_stage))
                
        except queue.Empty:
            continue
        except Exception as e:
            logger.error("回复生成异常: %s", e)


def adb_sender_thread(reply_task_queue, responder):
    """独立的 ADB 发送线程"""
    logger.info("ADB 发送执行线程启动...")
    while True:
        try:
            task = reply_task_queue.get(timeout=2.0)
            if isinstance(task, tuple):
                reply_text, current_stage = task
            else:
                reply_text, current_stage = task, "默认阶段"
                
            logger.debug("准备发送弹幕: %s (阶段: %s)", reply_text, current_stage)
            success = responder.send_reply(reply_text, sales_stage=current_stage)
            if not success:
                logger.warning("发送失败: %s", reply_text)
        except queue.Empty:
            continue
        except Exception as e:
            logger.error("ADB 发送异常: %s", e)


def main():
    logger.info("启动视频号直播间场控机器人 v3.0.0...")

    # 0. 初始化全局配置并在内存中传递 (Dependency Injection)
    app_config = AppConfig.from_env()

    # 1. 初始化所有共享组件 (单例)
    # 自动检测设备类型: iOS (WDA) 或 Android (ADB)
    try:
        device = DeviceController(mode="auto", config=app_config)
        logger.info("📱 设备类型: %s", device.device_type)
    except Exception as e:
        logger.error("设备初始化失败: %s", e)
        sys.exit(1)

    # iOS 模式下启动音频录制（替代 scrcpy）
    if device.is_ios:
        logger.info("🎧 启动 iOS 音频录制通道...")
        if device.start_ios_audio(chunk_seconds=5):
            logger.info("✅ iOS 音频录制已启动")
        else:
            logger.warning("⚠️ iOS 音频录制启动失败，ASR 功能不可用")

    # adb 变量保留名称兼容 responder，实际可能是 iOS 控制器
    adb = device

    # 预热全局 OCR 服务（所有模块共享同一个 reader）
    logger.info("预热全局 EasyOCR 模型...")
    OCRService.get_instance().get_reader()
    logger.info("全局 EasyOCR 预热完成")

    responder = Responder(app_config=app_config, adb=adb)
    danmu_listener = DanmuListener(app_config=app_config, adb=adb)
    audio_listener = AudioListener(device_serial=adb.device, asr_engine=app_config.ASR_ENGINE, app_config=app_config)
    sales_strategy = SalesStrategy(silence_timeout=60)

    # 2. 建立队列管道
    asr_text_queue = queue.Queue(maxsize=100)
    danmu_queue = queue.Queue(maxsize=1000)
    reply_task_queue = queue.Queue(maxsize=100)

    # 3. 构造并启动所有线程
    threads = {}

    # Thread 1: 录音监听
    if device.is_ios:
        # iOS 模式：跳过 scrcpy，音频由 DeviceController.start_ios_audio() 录制
        # AudioListener 监听 iOS 音频碎片目录
        def run_ios_audio_watcher():
            """监控 iOS 音频碎片目录，将 WAV 送入 DashScope 云端 ASR"""
            import glob
            import wave
            import numpy as np
            ios_audio_dir = "/tmp/ios_audio_chunks"
            os.makedirs(ios_audio_dir, exist_ok=True)
            processed = set()
            logger.info("🎧 iOS 音频监视器启动，监听: %s", ios_audio_dir)

            # ── 云端 ASR 状态 ──
            import dashscope
            from dashscope.audio.asr import Recognition, RecognitionCallback, RecognitionResult
            asr_key = app_config.ASR_API_KEY
            if asr_key:
                dashscope.api_key = asr_key
            logger.info("DashScope ASR Key 已配置 (前6位: %s...)", asr_key[:6] if asr_key else "空")

            _asr_connected = False
            _asr_error = False
            _rec = None
            _ws_lock = threading.Lock()  # 防止并发重连

            class _IOSASRCallback(RecognitionCallback):
                def on_open(self):
                    nonlocal _asr_connected
                    _asr_connected = True
                    logger.info("iOS DashScope WebSocket 已连接")

                def on_close(self):
                    nonlocal _asr_connected
                    _asr_connected = False
                    logger.debug("iOS DashScope WebSocket 已关闭")

                def on_event(self, result):
                    sentence = result.get_sentence()
                    if sentence:
                        text = sentence.get("text", "").strip()
                        is_end = RecognitionResult.is_sentence_end(sentence)
                        if text and is_end:
                            logger.info("[iOS Cloud ASR]: %s", text)
                            try:
                                asr_text_queue.put(text, timeout=1)
                            except queue.Full:
                                pass

                def on_error(self, result):
                    nonlocal _asr_error
                    if getattr(result, 'status_code', None) == 44:
                        return  # 静音断连，忽略
                    _asr_error = True
                    logger.debug("iOS DashScope ASR 错误: %s", result.message)

            _cb = _IOSASRCallback()

            def _ensure_ws():
                """按需建立 WebSocket 连接（有数据才连，空闲不断）"""
                nonlocal _rec, _asr_error
                with _ws_lock:
                    if _rec is not None and _asr_connected and not _asr_error:
                        return True
                    try:
                        if _rec:
                            try:
                                _rec.stop()
                            except Exception:
                                pass
                        _asr_error = False
                        _rec = Recognition(
                            model="paraformer-realtime-v2",
                            callback=_cb,
                            format="pcm",
                            sample_rate=16000,
                        )
                        _rec.start()
                        for _ in range(30):
                            if _asr_connected:
                                return True
                            time.sleep(0.1)
                        return False
                    except Exception as e:
                        logger.debug("iOS WS 连接失败: %s", e)
                        return False

            while True:
                try:
                    wav_files = sorted(glob.glob(f"{ios_audio_dir}/chunk_*.wav"))
                    for wf in wav_files:
                        if wf not in processed:
                            processed.add(wf)
                            # 读取 WAV（48kHz, 2ch, int16），转为 16kHz mono PCM 推给 ASR
                            try:
                                with wave.open(wf, "rb") as wf_reader:
                                    n_channels = wf_reader.getnchannels()
                                    sample_rate = wf_reader.getframerate()
                                    raw = wf_reader.readframes(wf_reader.getnframes())
                            except Exception as e:
                                logger.error("读取 WAV 失败: %s", e)
                                continue

                            pcm = np.frombuffer(raw, dtype=np.int16)
                            if n_channels == 2:
                                pcm = pcm.reshape(-1, 2).mean(axis=1)
                            # 降采样到 16kHz
                            if sample_rate != 16000:
                                ratio = sample_rate // 16000
                                pcm = pcm[::ratio]

                            if not _ensure_ws():
                                logger.debug("ASR WS 未就绪，跳过 %s", wf)
                                continue

                            try:
                                _rec.send_audio_frame(pcm.tobytes())
                            except Exception as e:
                                logger.warning("推送音频帧失败: %s", str(e)[:80])
                                _asr_error = True

                    time.sleep(1)
                except Exception as e:
                    logger.error("iOS 音频监视异常: %s", e)
                    time.sleep(3)

        t_audio = threading.Thread(target=run_ios_audio_watcher, daemon=True, name="Thread-Audio-iOS")
        t_audio.start()
        threads["Audio"] = (t_audio, run_ios_audio_watcher)
    else:
        # Android 模式：原有 AudioListener
        audio_listener = AudioListener(device_serial=adb.device, asr_engine=app_config.ASR_ENGINE, app_config=app_config)

        def run_audio_listener():
            audio_listener.start_listening(callback=lambda text: asr_text_queue.put(text))
            while audio_listener.is_running:
                time.sleep(1)
        t_audio = threading.Thread(target=run_audio_listener, daemon=True, name="Thread-Audio")
        t_audio.start()
        threads["Audio"] = (t_audio, run_audio_listener)

    # Thread 2: 销售阶段策略判定
    def run_strategy():
        run_strategy_mock(sales_strategy, asr_text_queue)
    t_strategy = threading.Thread(target=run_strategy, daemon=True, name="Thread-Strategy")
    t_strategy.start()
    threads["Strategy"] = (t_strategy, run_strategy)
    
    # Thread 3: 弹幕监听器 (堵塞型)
    def run_danmu_listener():
        danmu_listener.start_listening(callback=lambda u, m: danmu_queue.put((u, m)))
    t_danmu = threading.Thread(target=run_danmu_listener, daemon=True, name="Thread-Danmu")
    t_danmu.start()
    threads["Danmu"] = (t_danmu, run_danmu_listener)

    # Thread 4: 回复生成
    def run_generate():
        generate_reply_thread(danmu_queue, reply_task_queue, responder, sales_strategy)
    t_generate = threading.Thread(target=run_generate, daemon=True, name="Thread-Generate")
    t_generate.start()
    threads["Generate"] = (t_generate, run_generate)

    # Thread 5: ADB 点击与发送
    def run_sender():
        adb_sender_thread(reply_task_queue, responder)
    t_adb_sender = threading.Thread(target=run_sender, daemon=True, name="Thread-Sender")
    t_adb_sender.start()
    threads["Sender"] = (t_adb_sender, run_sender)

    logger.info("五大核心异步线程已全部就绪启动！✅")

    # 4. Watchdog 高可用守护循环
    consecutive_adb_failures = 0
    gc_counter = 0  # GC 计数器：每 30 轮（5 分钟）执行一次
    try:
        while True:
            time.sleep(10)
            gc_counter += 1
            
            # A. 监控内存爆炸防崩溃 (由于长时间开播 OCR 和 LLM 可能导致的泄露)
            if danmu_listener._seen_texts is not None and len(danmu_listener._seen_texts) > 500:
                logger.info("Watchdog: 清理弹幕去重缓存防止 OOM")
                while len(danmu_listener._seen_texts) > 200:
                    try:
                        danmu_listener._seen_texts.popitem(last=False)
                    except KeyError:
                        break
            
            # 每 5 分钟执行一次垃圾回收（而非每 10 秒）
            if gc_counter >= 30:
                gc.collect()
                gc_counter = 0

            # B. 监控线程是否存活，如果崩溃尝试重启 (以核心产生侧为主)
            for t_name, (th, func) in threads.items():
                if not th.is_alive():
                    logger.warning("Watchdog: 检测到核心抓取线程 %s 挂掉，准备重启...", t_name)
                    new_th = threading.Thread(target=func, daemon=True, name=f"Thread-{t_name}-Restart")
                    new_th.start()
                    threads[t_name] = (new_th, func)

            # C. 监控设备离线自动断线重连
            if not adb.is_alive():
                logger.error("Watchdog: 检测到设备离线！准备触发断线重连！(%d/5次重试)", consecutive_adb_failures + 1)
                consecutive_adb_failures += 1
                try:
                    if device.is_ios:
                        # iOS: WDA 重连 — 重新扫描
                        from core.apple_device_controller import scan_wda_on_wifi
                        found = scan_wda_on_wifi(timeout=3.0)
                        if found:
                            logger.info("Watchdog: 重新发现 iOS 设备 %s", found[0])
                            device._impl._connect(found[0])
                            if adb.is_alive():
                                logger.info("Watchdog: iOS WDA 重连成功 ✅")
                                consecutive_adb_failures = 0
                    else:
                        # Android: 原有 ADB 重连逻辑
                        import subprocess
                        subprocess.run(["adb", "kill-server"], timeout=5)
                        subprocess.run(["adb", "start-server"], timeout=10)
                        subprocess.run(["adb", "connect", adb.device], timeout=10)

                        if adb.is_alive():
                            logger.info("Watchdog: ADB 重连恢复成功 ✅")
                            consecutive_adb_failures = 0
                            adb._kill_uia2_server()
                except Exception as e:
                    logger.error("Watchdog: 设备断线自动恢复失败: %s", e)

                if consecutive_adb_failures > 5:
                    logger.critical("设备连续重连失败 5 次！请人工介入检查！")
            else:
                consecutive_adb_failures = 0

    except KeyboardInterrupt:
        logger.info("收到中止信号，正在关闭系统中...")
        if not device.is_ios:
            audio_listener.stop_listening()
        danmu_listener.stop_listening()
        if device.is_ios:
            device.stop_ios_audio()
        device.cleanup()
        time.sleep(1)
        logger.info("系统安全退出")

if __name__ == '__main__':
    main()
