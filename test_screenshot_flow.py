import sys
import time
from pathlib import Path
sys.path.append(str(Path.cwd()))
from config.settings import AppConfig
from core.adb_controller import ADBController
from core.responder import Responder

def test_flow():
    config = AppConfig.from_env()
    adb = ADBController(config)
    resp = Responder(app_config=config, adb=adb)
    
    print("Start flow...")
    img_before = adb.screenshot()
    img_before.save("step1_before_chat.png")
    
    chat_pos = resp._find_button_cached_or_ocr(["聊一聊", "说点什么"], img_before)
    if not chat_pos:
        print("未找到聊一聊")
        return
        
    print(f"点击 {chat_pos}")
    adb.tap(chat_pos[0], chat_pos[1])
    time.sleep(1.5)
    
    img_after_chat = adb.screenshot()
    img_after_chat.save("step2_after_chat.png")
    
    print("输入文字...")
    adb.input_text("想买")
    time.sleep(0.8)
    
    img_with_input = adb.screenshot()
    img_with_input.save("step3_with_input.png")
    
    send_pos = resp._find_button_cached_or_ocr(["发送", "发表"], img_with_input)
    if send_pos:
        print(f"点击发送 {send_pos}")
        adb.tap(send_pos[0], send_pos[1])
    else:
        print("未找到发送")
        
    time.sleep(2)
    img_after_send = adb.screenshot()
    img_after_send.save("step4_after_send.png")
    print("Done")

if __name__ == "__main__":
    test_flow()
