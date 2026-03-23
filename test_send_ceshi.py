import time
import logging
import sys
import easyocr
import platform

# 强制将标准输出和标准错误均设为无缓冲
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

from config.settings import AppConfig
from core.adb_controller import ADBController
from core.responder import Responder

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def main():
    logger.info("--- 开始初始化测试脚本 ---")
    cfg = AppConfig.from_env()
    adb = ADBController(config=cfg)
    logger.info("加载 EasyOCR 中... (可能需要1分钟)")
    reader = easyocr.Reader(['ch_sim'], gpu=False, verbose=False)
    responder = Responder(app_config=cfg, adb=adb, ocr_reader=reader)

    print("\n" + "="*50)
    print("开始发送3条测试消息 (文本: '测试')")
    print("="*50 + "\n")

    for i in range(1, 4):
        print(f"--- 准备发送第 {i} 条 ---")
        # 直接调用底层的 _do_send 测试发送逻辑
        success = responder._do_send("测试")
        if success:
            print(f"✅ 第 {i} 条成功\n")
        else:
            print(f"❌ 第 {i} 条失败\n")
        
        if i < 3:
            print("等待 10 秒后发送下一条...")
            time.sleep(10)

    print("=== 测试完毕 ===")

if __name__ == '__main__':
    main()
