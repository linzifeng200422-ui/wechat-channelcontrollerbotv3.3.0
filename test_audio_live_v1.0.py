"""
test_audio_live_v1.0.py — SCK 引擎实时语音识别测试
用 ScreenCaptureKit 采集 macOS 系统音频 → FunASR paraformer-zh 离线识别
确保电脑正在播放直播间声音，Ctrl+C 退出
"""
import sys, os, time, logging
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(
  level=logging.INFO,
  format="%(asctime)s [%(name)s] %(levelname)s: %(message)s"
)
logger = logging.getLogger("test_audio_live")

from core.audio_listener import AudioListener

def main():
  print("=" * 60)
  print("  实测：SCK 引擎采集系统音频 → FunASR 实时识别")
  print("=" * 60)
  print()
  print("▶ 确保电脑正在播放直播间/视频声音")
  print("▶ Ctrl+C 退出")
  print()

  # 强制 sck 引擎（ScreenCaptureKit，无需声卡/麦克风）
  listener = AudioListener(force_engine="sck")
  print(f"引擎: {listener.engine}")

  recognized = []

  def on_speech(text: str):
    recognized.append(text)
    print(f"  🎙 [{len(recognized):03d}] {text}")

  print("加载 FunASR 模型（首次约 30-60s，后续秒加载）...")
  listener.start_listening(callback=on_speech)
  print("✅ 开始监听，等待声音...\n")

  try:
    while True:
      time.sleep(1)
  except KeyboardInterrupt:
    print(f"\n用户中止。共识别 {len(recognized)} 条语音。")
    listener.stop_listening()

if __name__ == "__main__":
  main()
