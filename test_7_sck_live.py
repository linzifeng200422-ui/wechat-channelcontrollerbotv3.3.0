"""
test_7_sck_live.py — Mac 系统音频采集 + 云端 ASR 实时测试

原理：用 ScreenCaptureKit 直接抓取 Mac 系统正在播放的所有声音
适用于：scrcpy 投屏带声音场景 / Mac 上播放任何音视频
不需要麦克风、不需要虚拟声卡、不需要手机 Root
"""
import sys, os, time, logging

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(
  level=logging.INFO,
  format="%(asctime)s [%(name)s] %(levelname)s: %(message)s"
)
logger = logging.getLogger("test_sck_live")

from config.settings import AppConfig
from core.audio_listener import AudioListener

def main():
  print("=" * 60)
  print("  测试 7：SCK 引擎采集 Mac 系统音频 → 云端 ASR 实时识别")
  print("=" * 60)
  print()
  print("▶ 确保 Mac 正在播放声音（scrcpy 投屏声音 / 视频 / 音乐）")
  print("▶ Ctrl+C 退出")
  print()

  cfg = AppConfig.from_env()

  # 强制 sck 引擎（ScreenCaptureKit，无需声卡/麦克风）
  listener = AudioListener(force_engine="sck", app_config=cfg)
  print(f"引擎: {listener.engine}")

  recognized = []

  def on_speech(text: str):
    recognized.append(text)
    print(f"  🎙 [{len(recognized):03d}] {text}")

  listener.start_listening(callback=on_speech)
  print("✅ 开始监听 Mac 系统音频，等待声音...\n")

  try:
    while True:
      time.sleep(1)
  except KeyboardInterrupt:
    print(f"\n用户中止。共识别 {len(recognized)} 条语音。")
    listener.stop_listening()

if __name__ == "__main__":
  main()
