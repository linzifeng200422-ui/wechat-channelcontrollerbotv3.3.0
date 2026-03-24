import os
import time
from core.adb_controller import ADBController
from core.responder import Responder
from config.settings import AppConfig

def test_samsung_send():
    print("=== 开始真机发送测试 ===")
    os.environ['ADB_DEVICE'] = 'R5CW22R0Y7V'
    
    print("1. 初始化组件...")
    config = AppConfig.from_env()
    adb = ADBController()
    
    print("2. 初始化 Responder（OCR 自动从全局服务加载）...")
    responder = Responder(app_config=config, adb=adb)
    
    test_msg = "想买"
    print(f"4. 尝试发送: {test_msg}")
    
    success = responder.send_reply(test_msg)
    
    if success:
        print("✅ 测试通过！")
    else:
        print("❌ 测试失败！")

if __name__ == "__main__":
    test_samsung_send()
