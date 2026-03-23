"""
test_6_phone_audio.py — 真机实体手机音频采集与识别流测试

测试流程：
  1. 通过 scrcpy 采集真机(通过配置 ADB_DEVICE 指定)的底层系统音频或麦克风音频
  2. FunASR 流式识别
  3. 实时终端打印

使用前提：
  - 手机已通过 USB 或 WiFi ADB 连接到电脑 (可使用 adb devices 确认)
  - 手机上正在发语音、播放直播等
  - 确保安装了 scrcpy >= 2.0 且手机 Android >= 11
"""
import sys, os, time, logging

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 可以在这里硬编码手机号或走环境变量
DEVICE_ID = os.environ.get("ADB_DEVICE", "R5CW22R0Y7V")
os.environ["ADB_DEVICE"] = DEVICE_ID
# 允许用户通过环境变量切换音频源，默认推荐用真机的 mic (如果想拿手机内部播放的声音，也可改成 output)
AUDIO_SOURCE = os.environ.get("SCRCPY_AUDIO_SOURCE", "mic")
os.environ["SCRCPY_AUDIO_SOURCE"] = AUDIO_SOURCE

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s"
)
logger = logging.getLogger("test_phone_audio")

from core.audio_listener import AudioListener
from config.settings import AppConfig

def main():
    print("=" * 60)
    print(f"  测试 6：[真机实体手机音频采集] -> FunASR 实录实译")
    print(f"  当前目标设备: {DEVICE_ID}  (可通过 ADB_DEVICE 环境变量修改)")
    print(f"  当前音频源: {AUDIO_SOURCE}  (可通过 SCRCPY_AUDIO_SOURCE 修改，可选 mic 或 output)")
    print("=" * 60)
    print("▶ 确保真机正在发出声音或讲话")
    print("▶ Ctrl+C 退出测试")
    print()

    cfg = AppConfig.from_env()

    # 初始化 AudioListener, 强制使用 scrcpy 引擎获取真机音频
    print("[1/3] 初始化 AudioListener (force_engine='scrcpy')...")
    try:
        audio = AudioListener(force_engine="scrcpy", device_serial=DEVICE_ID, app_config=cfg)
    except Exception as e:
        print(f"❌ AudioListener 初始化失败: {e}")
        return

    recognized = []
    def on_speech(text: str):
        recognized.append(text)
        print(f"  🎙 [{len(recognized):03d}] {text}")

    print("[2/3] 加载语音识别模型（首次启动需等待 10-30s)...")
    print()

    try:
        audio.start_listening(callback=on_speech)
        print("[3/3] ✅ 开始监听，请在真机上说话或播放声音...")
        print()

        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        print()
        print(f"用户中止测试。共识别 {len(recognized)} 条语音。")
        audio.stop_listening()

if __name__ == "__main__":
    main()
