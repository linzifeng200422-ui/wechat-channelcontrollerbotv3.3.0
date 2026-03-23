import os
import sys
import time

# 添加项目根目录到 sys.path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import AppConfig
from core.adb_controller import ADBController
from core.responder import Responder

def main():
    TOTAL = 3
    INTERVAL = 10
    REPLY_TEXT = "想买"

    print(f"=== 开始场景连发测试: 每{INTERVAL}秒发送1次，共{TOTAL}次 ===")
    config = AppConfig()
    
    try:
        adb = ADBController(config)
        print(f"✅ ADB 连接成功, 当前设备: {adb.device}")
        
        responder = Responder(app_config=config, adb=adb)
        
        old_clip = adb.get_clipboard()
        print(f"当前真机系统原始剪贴板内容: [{old_clip}]\n")
        
        for i in range(1, TOTAL + 1):
            print(f"--- [第 {i}/{TOTAL} 次发送] 准备发送内容: [{REPLY_TEXT}] ---")
            responder._last_reply_time = 0
            responder._sent_history.clear()  # 测试时绕过真实去重策略
            
            start_time = time.time()
            result = responder.send_reply(REPLY_TEXT, sales_stage="默认阶段")
            cost_time = time.time() - start_time
            
            print(f"发送动作结束, 耗时: {cost_time:.2f}秒, 结果: {'✅ 成功' if result else '❌ 失败'}\n")
            
            if i < TOTAL:
                print(f"等待 {INTERVAL} 秒后进行下一次发送...\n")
                time.sleep(INTERVAL)
                
        time.sleep(1) 
        new_clip = adb.get_clipboard()
        print("=== 最终环境状态检查 ===")
        print(f"当前真机系统剪贴板内容: [{new_clip}]")
        if old_clip == new_clip:
            print(f"✅ 连发{TOTAL}次后，系统剪贴板依然完美复原，隐写成功！")
        else:
            print("⚠️ 剪贴板恢复失败或发生改变。")
            
    except Exception as e:
        print(f"测试出错: {e}")

if __name__ == "__main__":
    main()
