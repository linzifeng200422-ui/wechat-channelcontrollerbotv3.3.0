"""
test_audio_3min.py — 测试音频采集与识别流 3 分钟

1. 使用 sounddevice 引擎（电脑麦克风/BlackHole）采集音频
2. FunASR 离线模型或 DashScope 识别音频
3. 持续运行 3 分钟（180秒）后自动退出并展示摘要
"""

import sys, os, time, logging
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s"
)
logger = logging.getLogger("test_audio_3min")

from core.audio_listener import AudioListener
from config.settings import AppConfig

def main():
    print("=" * 60)
    print("  测试：音频采集与识别（运行 3 分钟）")
    print("=" * 60)
    print("▶ 正在初始化...")

    cfg = AppConfig.from_env()

    # 初始化 AudioListener, 强制使用 sounddevice 以使用 Mac 麦克风
    try:
        audio = AudioListener(force_engine="sounddevice", app_config=cfg)
    except Exception as e:
        print(f"❌ AudioListener 初始化失败: {e}")
        return

    recognized_texts = []
    
    def on_speech(text: str):
        recognized_texts.append({
            "time": datetime.now().strftime("%H:%M:%S"),
            "text": text
        })
        print(f"  🎙 [{datetime.now().strftime('%H:%M:%S')}] 主播侧收音: {text}")

    try:
        audio.start_listening(callback=on_speech)
        print("✅ 开始监听，测试将运行 3 分钟（180秒）...")
        print("▶ 请播放一些有声音的视频或对着麦克风说话...")
        print()

        start_time = time.time()
        while time.time() - start_time < 180:
            remaining = int(180 - (time.time() - start_time))
            if remaining % 30 == 0:
                print(f"  ⌛ 测试还剩 {remaining} 秒，已识别 {len(recognized_texts)} 条语音...")
            time.sleep(1)

    except KeyboardInterrupt:
        print("\n用户手动中止测试。")
    finally:
        audio.stop_listening()
        print("=" * 60)
        print(f"  测试结束，共识别出 {len(recognized_texts)} 条语音内容：")
        for idx, item in enumerate(recognized_texts, 1):
            print(f"  {idx}. [{item['time']}] {item['text']}")
        print("=" * 60)

if __name__ == "__main__":
    main()
