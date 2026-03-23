from core.adb_controller import ADBController
from config.settings import AppConfig
import time

def test_no_keyboard_paste():
    cfg = AppConfig.from_env()
    adb = ADBController(cfg)
    
    print("1. 点击聊一聊 (177, 2879)")
    adb.tap(177, 2879)
    time.sleep(1.0) # 等键盘弹起
    
    print("2. 按 Back 收起键盘")
    adb.press_back()
    time.sleep(1.0) # 等键盘收起
    
    print("3. 执行剪贴板粘贴: '屏蔽键盘测试'")
    adb.input_text("屏蔽键盘测试")
    time.sleep(1.0)
    
    print("4. 截图检查是否粘贴成功且无键盘")
    img = adb.screenshot()
    img.save("/tmp/keyboard_test.png")
    print("已保存到 /tmp/keyboard_test.png。现在点击发送 (1306, 2874)")
    
    adb.tap(1306, 2874)
    print("测试完毕。")

if __name__ == "__main__":
    test_no_keyboard_paste()
