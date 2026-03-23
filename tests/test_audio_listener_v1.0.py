import sys
import time
import logging
from pathlib import Path

# 将上一级目录加入 sys.path 以便导入 core
project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

from core.audio_listener import AudioListener

def setup_logger():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(message)s',
        handlers=[logging.StreamHandler(sys.stdout)]
    )

def test_microphone_streaming():
    """
    独立测试：启动 AudioListener，通过麦克风（或 BlackHole）持续采集并调用 FunASR 流式识别
    """
    setup_logger()
    logger = logging.getLogger(__name__)
    
    logger.info("=========================================")
    logger.info("开始测试：视频号场控机器人 V2.0 听觉基座")
    logger.info("=========================================")
    
    # 打印可用设备，方便确认手机/电脑声音线路
    AudioListener.list_audio_devices()
    
    # 初始化监听器，专门监听同设备上的网页/直播间声音（需系统输出设为 BlackHole）
    listener = AudioListener.create_for_computer_audio() 
    
    try:
        listener.start_listening()
        logger.info("守护进程已阻塞，请试着对麦克风说话。按 Ctrl+C 退出...")
        while True:
            time.sleep(1)
            
    except KeyboardInterrupt:
        logger.info("\n收到退出信号...")
    finally:
        listener.stop_listening()
        logger.info("测试结束。")

if __name__ == '__main__':
    test_microphone_streaming()
