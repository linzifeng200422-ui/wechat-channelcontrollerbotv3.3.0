import sys
import os
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config.settings import AppConfig
from core.adb_controller import ADBController
from core.responder import Responder

def main():
    print("=== 测试 2：LLM 大语言模型生成 & ADB 模拟器发送 ===\n")
    app_config = AppConfig.from_env()
    
    try:
        print("检查 ADB 模拟器连接状态...")
        adb = ADBController()
    except Exception as e:
        print(f"ADB 初始化失败，请打开 MuMu 模拟器并确保 adb connect，报错: {e}")
        return
        
    responder = Responder(app_config=app_config, adb=adb)
    
    # 模拟几种直播间的弹幕和所处阶段
    test_cases = [
        ("张三", "主播，这个有运费险吗？", "RISK_REVERSAL"),
        ("李四", "多少钱啊", "PRICE_REVEAL"),
        ("王五", "刚进来，这是干嘛的", "HOOK_RETENTION")
    ]
    
    for username, msg, stage in test_cases:
        print(f"\n[模拟情景] 阶段: {stage} | 弹幕: {username} 说「{msg}」")
        
        reply = responder.generate_reply(username, msg, sales_stage=stage, product_info="直播间主推爆品")
        print(f"[@{username}] LLM 思考出的话术: {reply}")
        
        print("开始指使 ADB 模拟点击屏幕「聊一聊」并发送文字...")
        success = responder.send_reply(reply, sales_stage=stage)
        if success:
            print("=> 发送成功！(请看模拟器屏幕是否有动作)")
        else:
            print("=> 发送失败！(可能被拉长冷却时间拦截了，或者 OCR 没找到按钮)")
            
        time.sleep(12)  # 等待超过最长冷却期(10s)，确保下一条能发出去

    print("\n测试结束。")

if __name__ == "__main__":
    main()
