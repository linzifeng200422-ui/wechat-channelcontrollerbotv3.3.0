import os
import sys
import time
from pathlib import Path

# 添加当前目录到环境变量
sys.path.insert(0, str(Path(__file__).parent))

from core.adb_controller import ADBController
from core.responder import Responder
from config.settings import AppConfig
from utils.logger import setup_logger

logger = setup_logger("test_send_silent")

def main():
    print("=== 开始真机静默发送测试 ===")
    cfg = AppConfig.from_env()
    
    # 强制指定设备
    if sys.argv[1:]:
        cfg.ADB_DEVICE = sys.argv[1]
    
    adb = ADBController(cfg)
    resp = Responder(app_config=cfg, adb=adb)
    
    test_msg = "想买"
    print(f"尝试静默发送: {test_msg}")
    
    # 直接调用底层发送，绕过时间冷却限制
    success = resp._do_send(test_msg)
    
    if success:
        print("✅ 发送执行完毕！请检查手机确认：1.是否成功发送 2.刚才全程是否有键盘弹起遮挡屏幕？")
    else:
        print("❌ 发送失败！")

if __name__ == "__main__":
    main()
