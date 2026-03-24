import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config.settings import AppConfig
from core.adb_controller import ADBController
from core.listener import DanmuListener

def main():
    print("=== 测试 3：视频号屏幕截图 & OCR 弹幕识别 ===")
    app_config = AppConfig.from_env()
    
    try:
        adb = ADBController()
    except Exception as e:
        print(f"ADB 获取失败: {e}")
        return
        
    print("正在通过全局 OCR 服务加载模型 (首次可能需要几秒钟)...")
    listener = DanmuListener(app_config=app_config, adb=adb)
    
    print("\n正在截屏视频号并进行 OCR 弹幕识别...")
    
    danmu_list = listener._scan_danmu()
    if not danmu_list:
        print("=> 未识别到任何有效的观众新弹幕。请多发几条弹幕后重试。")
    else:
        print(f"=> 成功识别到 {len(danmu_list)} 条 OCR 原始文本：")
        for i, text in enumerate(danmu_list, 1):
            print(f"   [{i}] {text}")
            
if __name__ == "__main__":
    main()
