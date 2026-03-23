"""
test_phone_audio.py — 真机音频获取独立测试

测试流程：
  1. 检测 ADB 连接的真机
  2. 启动 scrcpy 音频转发（手机音频 → Mac 扬声器）
  3. 启动 SCK 引擎采集系统音频
  4. 运行 10 秒，打印音频 RMS 能量值
  5. 如果有 DashScope key，同时测试 ASR 识别
"""
import sys
import time
import subprocess
import signal
import numpy as np
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from config.settings import AppConfig
from core.adb_controller import ADBController
from utils.logger import setup_logger

logger = setup_logger("test_phone_audio")


def main():
  print("=" * 60)
  print("  真机音频获取测试")
  print("=" * 60)

  # 1. 检测设备
  print("\n[步骤 1] 检测 ADB 设备...")
  try:
    cfg = AppConfig.from_env()
    adb = ADBController(config=cfg)
    print(f"  ✅ 设备: {adb.device}")
    print(f"  ✅ 类型: {'物理真机' if adb.is_physical_device else '模拟器'}")
  except Exception as e:
    print(f"  ❌ ADB 连接失败: {e}")
    return

  if not adb.is_physical_device:
    print("  ⚠️ 检测到模拟器，此测试专为真机设计")
    print("  模拟器请使用 sounddevice/BlackHole 方案")
    return

  # 2. 启动 scrcpy 音频转发
  print("\n[步骤 2] 启动 scrcpy 音频转发...")
  scrcpy_cmd = [
    "scrcpy", "-s", adb.device,
    "--no-video",
    "--audio-source=output",
    "--audio-buffer=50",
  ]
  scrcpy_proc = None
  try:
    scrcpy_proc = subprocess.Popen(
      scrcpy_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
    )
    print(f"  ✅ scrcpy 已启动 (PID={scrcpy_proc.pid})")
    print("  等待 3 秒让 scrcpy server 在手机端启动...")
    time.sleep(3)

    # 检查是否崩溃
    if scrcpy_proc.poll() is not None:
      err = scrcpy_proc.stderr.read(500).decode(errors='replace')
      print(f"  ❌ scrcpy 启动失败: {err[:200]}")
      return
    print("  ✅ scrcpy 运行正常")
  except FileNotFoundError:
    print("  ❌ 找不到 scrcpy，请执行: brew install scrcpy")
    return

  # 3. 启动 SCK 音频采集
  print("\n[步骤 3] 启动 SCK (ScreenCaptureKit) 音频采集...")
  sck_bin = (
    Path(__file__).parent / "tools" / "systemAudioDump" / "bin" / "SystemAudioDump"
  )
  if not sck_bin.exists():
    sck_bin = (
      Path(__file__).parent / "tools" / "systemAudioDump" / ".build"
      / "arm64-apple-macosx" / "release" / "SystemAudioDump"
    )
  if not sck_bin.exists():
    print(f"  ❌ SystemAudioDump 二进制不存在: {sck_bin}")
    if scrcpy_proc:
      scrcpy_proc.terminate()
    return

  print(f"  使用二进制: {sck_bin}")
  sck_proc = subprocess.Popen(
    [str(sck_bin)], stdout=subprocess.PIPE, stderr=subprocess.PIPE
  )
  print(f"  ✅ SCK 进程已启动 (PID={sck_proc.pid})")

  # 4. 读取 10 秒音频数据并分析
  print("\n[步骤 4] 采集 10 秒音频数据...")
  print("  📢 请确保手机正在播放声音（打开直播间/播放视频）")
  print("-" * 50)

  CHUNK = 9600  # 0.1s @24kHz stereo 16bit
  start = time.time()
  total_frames = 0
  max_rms = 0.0
  has_audio = False
  rms_values = []

  while time.time() - start < 10:
    if sck_proc.poll() is not None:
      err = sck_proc.stderr.read(500).decode(errors='replace')
      print(f"  ❌ SCK 进程意外退出: {err[:200]}")
      break

    raw = sck_proc.stdout.read(CHUNK)
    if not raw:
      continue

    safe_len = (len(raw) // 4) * 4
    if safe_len == 0:
      continue

    # int16 stereo → mono → float32
    pcm = np.frombuffer(raw[:safe_len], dtype=np.int16).reshape(-1, 2)
    mono = pcm.mean(axis=1)
    float_data = (mono / 32768.0).astype(np.float32)
    rms = float(np.sqrt(np.mean(float_data ** 2)))

    total_frames += len(float_data)
    rms_values.append(rms)
    if rms > max_rms:
      max_rms = rms
    if rms > 0.005:
      has_audio = True

    elapsed = time.time() - start
    bar = "█" * int(rms * 200) + "░" * max(0, 20 - int(rms * 200))
    print(f"  {elapsed:5.1f}s  RMS={rms:.4f}  [{bar}]")

  # 5. 汇总结果
  print("-" * 50)
  print(f"\n[结果汇总]")
  print(f"  采集时长: {time.time() - start:.1f}s")
  print(f"  总帧数: {total_frames}")
  print(f"  最大 RMS: {max_rms:.4f}")
  avg_rms = np.mean(rms_values) if rms_values else 0
  print(f"  平均 RMS: {avg_rms:.4f}")

  if has_audio:
    print(f"\n  ✅ 音频获取成功！检测到有效声音信号")
    print(f"  → SCK 引擎工作正常，可以用于 ASR 识别")
  else:
    print(f"\n  ❌ 未检测到有效声音（全部低于 0.005 阈值）")
    print(f"  可能原因:")
    print(f"    1. 手机没有在播放声音")
    print(f"    2. scrcpy 没有成功转发音频到 Mac 扬声器")
    print(f"    3. Mac 系统音量太低或静音")
    print(f"    4. SCK 权限问题（需要在系统偏好设置中授权屏幕录制）")

  # 6. 清理
  print("\n[清理] 停止进程...")
  sck_proc.terminate()
  if scrcpy_proc:
    scrcpy_proc.terminate()
  print("  ✅ 全部进程已停止")


if __name__ == '__main__':
  main()
