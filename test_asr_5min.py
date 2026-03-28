"""
test_asr_5min.py — 5 分钟系统音频 ASR 识别测试
SCK 引擎采集 Mac 系统音频 → 云端 ASR 实时识别
5 分钟后自动停止并汇总
"""
import sys, os, time, logging

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(
  level=logging.INFO,
  format="%(asctime)s [%(name)s] %(levelname)s: %(message)s"
)
logger = logging.getLogger("test_asr_5min")

from config.settings import AppConfig
from core.audio_listener import AudioListener

DURATION = 300  # 5 分钟

def main():
  print("=" * 60)
  print("  5 分钟 ASR 测试：小青蛙外放 + SCK 抓麦直连 DashScope 云端")
  print("=" * 60)
  print()
  print("▶ 测试将在 300s 后自动停止")
  print()

  cfg = AppConfig.from_env()
  listener = AudioListener(force_engine="sck", asr_engine="cloud", app_config=cfg)
  print(f"引擎: {listener.engine}")

  recognized = []
  start_time = time.time()

  def on_speech(text: str):
    elapsed = time.time() - start_time
    mins = int(elapsed // 60)
    secs = int(elapsed % 60)
    recognized.append((elapsed, text))
    print(f"  🎙 [{mins:02d}:{secs:02d}] [{len(recognized):03d}] {text}")

  listener.start_listening(callback=on_speech)
  print("✅ 开始监听 Mac 系统音频...\n")

  try:
    while time.time() - start_time < DURATION:
      time.sleep(1)
      remaining = DURATION - (time.time() - start_time)
      if int(remaining) % 60 == 0 and int(remaining) > 0 and int(remaining) != DURATION:
        mins_left = int(remaining) // 60
        print(f"  ⏱ 剩余 {mins_left} 分钟...")
  except KeyboardInterrupt:
    print("\n用户提前中止。")

  listener.stop_listening()
  elapsed_total = time.time() - start_time

  print()
  print("=" * 60)
  print(f"  测试结束 | 运行 {elapsed_total:.0f}s | 共识别 {len(recognized)} 条")
  print("=" * 60)
  print()

  if recognized:
    print("📝 完整识别记录：")
    print("-" * 60)
    for elapsed, text in recognized:
      mins = int(elapsed // 60)
      secs = int(elapsed % 60)
      print(f"  [{mins:02d}:{secs:02d}] {text}")
    print("-" * 60)
  else:
    print("⚠️ 未识别到任何语音，请检查：")
    print("  1. Mac 是否正在播放声音")
    print("  2. SystemAudioDump 是否正常工作")

if __name__ == "__main__":
  main()
