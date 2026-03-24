"""
test_audio_code44.py — 测试精修2: 静音断连容灾 (code44 不计失败)

测试场景：
1. 启动 SCK 引擎采集系统声音（不播放任何东西 = 纯静音环境）
2. 阿里百炼收到持续静音后会返回 code=44 (NO_VALID_AUDIO_ERROR) 并断开
3. 验证修改后的行为：
   - on_error 中 code44 走 DEBUG 日志（不是 WARNING）
   - 外层循环等 3 秒后静默重连
   - _cloud_failures 计数器不递增
   - 不会触发 FunASR 本地降级

测试方式：运行 3 分钟，期间不播放任何声音，观察日志确认：
  ✅ 出现 "静音断开 (code=44)" DEBUG 日志
  ✅ 出现 "静音断连(code44)，等待 3s 后静默重连..." DEBUG 日志
  ✅ 出现 "WebSocket 重连成功" INFO 日志
  ❌ 不应出现 "WebSocket 重连失败 (连续 X 次)" WARNING
  ❌ 不应出现 "云端 ASR 连续失败 X 次，自动降级到本地 FunASR" ERROR
"""

import sys, os, time, logging
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 关键：开启 DEBUG 级别以看到 code44 相关日志
logging.basicConfig(
  level=logging.DEBUG,
  format="%(asctime)s [%(name)s] %(levelname)s: %(message)s"
)
# 降低噪音模块的日志级别
logging.getLogger("dashscope").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("websocket").setLevel(logging.WARNING)

logger = logging.getLogger("test_code44")

from core.audio_listener import AudioListener
from config.settings import AppConfig


def main():
  TEST_DURATION = 180  # 3 分钟

  print("=" * 60)
  print("  测试精修2: 静音断连容灾 (code44 不计失败)")
  print("=" * 60)
  print("▶ 请确保电脑不播放任何声音（纯静音测试）")
  print(f"▶ 测试将运行 {TEST_DURATION} 秒")
  print()

  cfg = AppConfig.from_env()

  try:
    audio = AudioListener(force_engine="sck", app_config=cfg)
  except Exception as e:
    print(f"❌ AudioListener 初始化失败: {e}")
    return

  # 统计计数器
  stats = {
    "reconnect_ok": 0,      # 静音重连成功次数
    "reconnect_fail": 0,    # 真正的重连失败次数（不应有）
    "recognized": 0,        # ASR 识别结果数（应该为 0）
    "degraded": False,      # 是否发生了 FunASR 降级（不应有）
  }

  def on_speech(text: str):
    stats["recognized"] += 1
    print(f"  🎙 [{datetime.now().strftime('%H:%M:%S')}] ASR: {text}")

  # 用 logging handler 钩子来统计关键日志
  class _StatsHandler(logging.Handler):
    def emit(self, record):
      msg = record.getMessage()
      if "WebSocket 重连成功" in msg and "静音" not in msg:
        # 重连成功（不区分静音/非静音，因为都走同一条日志）
        stats["reconnect_ok"] += 1
      if "WebSocket 重连失败" in msg:
        stats["reconnect_fail"] += 1
      if "自动降级到本地 FunASR" in msg:
        stats["degraded"] = True

  stats_handler = _StatsHandler()
  stats_handler.setLevel(logging.DEBUG)
  logging.getLogger("core.audio_listener").addHandler(stats_handler)

  try:
    audio.start_listening(callback=on_speech)
    print("✅ 监听已启动，静音环境下等待 code44 断连 + 自动重连...")
    print()

    start_time = time.time()
    while time.time() - start_time < TEST_DURATION:
      elapsed = int(time.time() - start_time)
      remaining = TEST_DURATION - elapsed
      # 每 30 秒报告一次进度
      if elapsed % 30 == 0 and elapsed > 0:
        print(f"  ⌛ 已运行 {elapsed}s / {TEST_DURATION}s | "
              f"重连成功: {stats['reconnect_ok']} | "
              f"重连失败: {stats['reconnect_fail']} | "
              f"识别: {stats['recognized']} | "
              f"降级: {stats['degraded']}")
      time.sleep(1)

  except KeyboardInterrupt:
    print("\n用户手动中止。")
  finally:
    audio.stop_listening()

    print()
    print("=" * 60)
    print("  测试结果汇总")
    print("=" * 60)
    print(f"  重连成功次数: {stats['reconnect_ok']}")
    print(f"  重连失败次数: {stats['reconnect_fail']}（应为 0）")
    print(f"  ASR 识别条数: {stats['recognized']}（静音环境应为 0）")
    print(f"  是否降级 FunASR: {'❌ 是（异常！）' if stats['degraded'] else '✅ 否'}")
    print()

    if stats["reconnect_fail"] == 0 and not stats["degraded"]:
      print("  ✅ 精修2 验证通过：code44 静音断连正常容灾，未降级")
    else:
      print("  ❌ 精修2 验证失败：存在异常重连失败或意外降级")
    print("=" * 60)


if __name__ == "__main__":
  main()
