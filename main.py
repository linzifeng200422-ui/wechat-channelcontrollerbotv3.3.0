"""
main.py — 全链路多线程守护核心 (Phase 6)
"""
import sys
import time
import queue
import threading
import gc

from utils.logger import setup_logger
from config.settings import AppConfig
from core.adb_controller import ADBController
from core.listener import DanmuListener
from core.responder import Responder
from core.audio_listener import AudioListener
from core.sales_strategy import SalesStrategy, run_strategy_mock
from core.ocr_service import OCRService
from core.vibe_tracker import VibeTracker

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
    logger.info("启动视频号直播间场控机器人 v2.2.4 (情绪感知版)...")

    # 0. 初始化全局配置并在内存中传递 (Dependency Injection)
    app_config = AppConfig.from_env()

    # 1. 初始化所有共享组件 (单例)
    try:
        adb = ADBController(config=app_config)
    except Exception as e:
        logger.error("ADB 初始化失败，可能模拟器未开启: %s", e)
        sys.exit(1)

    # 预热全局 OCR 服务（所有模块共享同一个 reader）
    logger.info("预热全局 EasyOCR 模型...")
    OCRService.get_instance().get_reader()
    logger.info("全局 EasyOCR 预热完成")

    # 创建情绪状态机并注入 Responder
    vibe_tracker = VibeTracker()
    responder = Responder(app_config=app_config, adb=adb)
    responder.vibe_tracker = vibe_tracker
    logger.info("✅ VibeTracker 情绪状态机已注入 Responder")
    danmu_listener = DanmuListener(app_config=app_config, adb=adb)
    audio_listener = AudioListener(device_serial=adb.device, asr_engine=app_config.ASR_ENGINE, app_config=app_config)
    sales_strategy = SalesStrategy(silence_timeout=60)

    # 2. 建立队列管道
    asr_text_queue = queue.Queue(maxsize=100)
    danmu_queue = queue.Queue(maxsize=1000)
    reply_task_queue = queue.Queue(maxsize=100)

    # 3. 构造并启动所有线程
    threads = {}

    # Thread 1: 录音监听 (start_listening 启动内部线程后立即返回，需要保持外层线程存活)
    def run_audio_listener():
        audio_listener.start_listening(callback=lambda text: asr_text_queue.put(text))
        # 阻塞等待直到 is_running 变为 False，防止 Watchdog 误判线程崩溃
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
                while len(danmu_listener._seen_texts) > 100:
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

            # C. 监控 ADB 离线自动断线重连
            if not adb.is_alive():
                logger.error("Watchdog: 检测到 ADB 离线！准备触发断线重连！(%d/5次重试)", consecutive_adb_failures + 1)
                consecutive_adb_failures += 1
                try:
                    # 尝试强制重启 ADB 服务
                    import subprocess
                    subprocess.run(["adb", "kill-server"], timeout=5)
                    subprocess.run(["adb", "start-server"], timeout=10)
                    subprocess.run(["adb", "connect", adb.device], timeout=10)
                    
                    if adb.is_alive():
                        logger.info("Watchdog: ADB 重连恢复成功 ✅")
                        consecutive_adb_failures = 0
                        # 重连后清理 UIA2 session 以便能够恢复粘贴
                        adb._kill_uia2_server()
                except Exception as e:
                    logger.error("Watchdog: ADB 断线自动恢复失败: %s", e)
                
                if consecutive_adb_failures > 5:
                    logger.critical("ADB 连续重连失败 5 次！请人工介入检查手机或模拟器！")
            else:
                consecutive_adb_failures = 0

    except KeyboardInterrupt:
        logger.info("收到中止信号，正在关闭系统中...")
        audio_listener.stop_listening()
        danmu_listener.stop_listening()
        time.sleep(1)
        logger.info("系统安全退出")

if __name__ == '__main__':
    main()
