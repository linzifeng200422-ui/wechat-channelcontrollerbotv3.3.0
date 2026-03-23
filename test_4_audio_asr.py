"""
test_4_audio_asr.py — 测试音频采集 + ASR + 销售阶段识别完整链路

测试流程：
  1. scrcpy 引擎采集模拟器（MuMu）的直播音频
  2. FunASR paraformer-zh-streaming 流式识别
  3. SalesStrategy 根据识别文本判断销售阶段
  4. 实时打印主播说话内容和阶段跃迁

使用前提：
  - 模拟器里正在播放/直播有声音
  - adb 设备已连接
  - scrcpy >= 2.0 且 Android >= 11

Ctrl+C 退出
"""
import sys, os, time, logging
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s"
)
logger = logging.getLogger("test_4")

from config.settings import AppConfig
from core.audio_listener import AudioListener
from core.sales_strategy import SalesStrategy

def main():
    print("=" * 60)
    print("  测试 4：scrcpy 音频采集 → FunASR 识别 → 销售阶段跃迁")
    print("=" * 60)
    print()
    print("▶ 确保模拟器里有直播/声音在播放")
    print("▶ Ctrl+C 退出测试")
    print()

    cfg = AppConfig.from_env()

    # 销售策略引擎，15s 静音触发重置
    strategy = SalesStrategy(app_config=cfg, silence_timeout=15)

    def on_stage_change(new_stage):
        print()
        print(f"  🔄 阶段跃迁 → [{new_stage}]")
        print()

    strategy.on_stage_change = on_stage_change

    print("[1/3] 初始化 AudioListener（将使用环境变量或自动检测引擎）...")
    try:
        # 修改为使用 Mac 麦克风（sounddevice）来物理收音真机
        audio = AudioListener(force_engine="sounddevice")
    except Exception as e:
        print(f"❌ AudioListener 初始化失败: {e}")
        return

    current_stage = [strategy.get_current_stage()]

    def on_speech(text: str):
        stage = strategy.get_current_stage()
        if stage != current_stage[0]:
            current_stage[0] = stage
        print(f"  🎙 [{stage}] 主播说: {text}")
        strategy.update_from_asr(text)

    print("[2/3] 加载 FunASR 模型（首次约需 30-60s）...")
    print("      （模型会缓存到 ~/.cache/modelscope，第二次秒加载）")
    print()

    try:
        audio.start_listening(callback=on_speech)
        print("[3/3] 开始监听，等待主播声音...")
        print()

        while True:
            strategy.check_silence_timeout()
            time.sleep(1)

    except KeyboardInterrupt:
        print()
        print("用户中止测试。")
        audio.stop_listening()
        print(f"最终销售阶段: {strategy.get_current_stage()}")

if __name__ == "__main__":
    main()
