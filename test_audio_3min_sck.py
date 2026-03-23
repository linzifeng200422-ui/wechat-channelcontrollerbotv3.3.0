"""
test_audio_3min_sck.py — 测试音频采集与识别流 3 分钟 (SCK引​擎)

使用 sck 引擎（ScreenCaptureKit）采集 Mac 系统声音
"""

import sys, os, time, logging
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s"
)
logger = logging.getLogger("test_audio_3min_sck")

from core.audio_listener import AudioListener
from config.settings import AppConfig

def main():
    print("=" * 60)
    print("  测试：音频采集与识别（SCK 引擎运行 3 分钟）")
    print("=" * 60)
    print("▶ 正在初始化...")

    cfg = AppConfig.from_env()

    # 初始化 AudioListener, 强制使用 sck 以采集系统混音
    try:
        audio = AudioListener(force_engine="sck", app_config=cfg)
    except Exception as e:
        print(f"❌ AudioListener 初始化失败: {e}")
        return

    recognized_texts = []
    
    def on_speech(text: str):
        recognized_texts.append({
            "time": datetime.now().strftime("%H:%M:%S"),
            "text": text
        })
        print(f"  🎙 [{datetime.now().strftime('%H:%M:%S')}] ASR 识别结果: {text}")

    try:
        audio.start_listening(callback=on_speech)
        print("✅ 开始监听声音，测试将运行 3 分钟（180秒）...")
        print("▶ 请在电脑上播放一段有声音的视频或直播...")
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
