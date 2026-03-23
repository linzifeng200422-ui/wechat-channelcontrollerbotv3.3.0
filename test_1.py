import sys
import os
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config.settings import AppConfig
from core.audio_listener import AudioListener
from core.sales_strategy import SalesStrategy

def main():
    print("=== 测试 1：麦克风收音 & 销售漏斗意图判定 ===")
    app_config = AppConfig.from_env()
    
    strategy = SalesStrategy(app_config=app_config, silence_timeout=15)
    
    def on_stage_change(new_stage):
        print(f"\n[大屏提示] 主播您好，当前已经切入： {new_stage} 阶段！\n")
        
    strategy.on_stage_change = on_stage_change
    
    print("正在初始化 AudioListener (使用电脑主板麦克风/声卡)...")
    try:
        audio = AudioListener.create_for_computer_audio()
    except Exception as e:
        print(f"麦克风初始化报错 (请检查是否有 sounddevice 库): {e}")
        return

    def on_speech(text):
        print(f"[主播说] : {text}")
        strategy.update_from_asr(text)

    try:
        print("启动监听... (对着麦克风说话，测试 LLM/正则 的阶段跃迁，15秒不说话会重置)")
        audio.start_listening(callback=on_speech)
        while True:
            strategy.check_silence_timeout()
            time.sleep(1)
    except KeyboardInterrupt:
        audio.stop_listening()
        print("\n测试终止。")

if __name__ == "__main__":
    main()
