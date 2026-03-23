"""
test_phone_audio_v2.py — 真机音频获取诊断（多方案对比）

诊断逻辑：
  方案 A: scrcpy output → SCK 采集（当前方案，已知被 FLAG_SECURE 封锁）
  方案 B: scrcpy mic → SCK 采集（mic 源可能绕过保护）
  方案 C: 纯 SCK 采集（不启动 scrcpy，看 Mac 本身有没有声音）

每个方案采集 5 秒，对比 RMS
"""
import sys
import time
import subprocess
import numpy as np
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

SCK_BIN = Path(__file__).parent / "tools" / "systemAudioDump" / "bin" / "SystemAudioDump"
if not SCK_BIN.exists():
  SCK_BIN = Path(__file__).parent / "tools" / "systemAudioDump" / ".build" / "arm64-apple-macosx" / "release" / "SystemAudioDump"

CHUNK = 9600
DEVICE = "R5CW22R0Y7V"


def capture_sck(seconds=5):
  """启动 SCK 采集指定秒数，返回 (max_rms, avg_rms, has_audio)"""
  proc = subprocess.Popen([str(SCK_BIN)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
  start = time.time()
  rms_list = []
  while time.time() - start < seconds:
    raw = proc.stdout.read(CHUNK)
    if not raw:
      continue
    safe_len = (len(raw) // 4) * 4
    if safe_len == 0:
      continue
    pcm = np.frombuffer(raw[:safe_len], dtype=np.int16).reshape(-1, 2)
    mono = pcm.mean(axis=1)
    fdata = (mono / 32768.0).astype(np.float32)
    rms = float(np.sqrt(np.mean(fdata ** 2)))
    rms_list.append(rms)
  proc.terminate()
  if not rms_list:
    return 0, 0, False
  mx = max(rms_list)
  avg = np.mean(rms_list)
  return mx, avg, mx > 0.005


def test_scheme(label, scrcpy_args=None, wait=3):
  """测试一个方案"""
  print(f"\n{'='*50}")
  print(f"  方案 {label}")
  print(f"{'='*50}")

  scrcpy_proc = None
  if scrcpy_args:
    print(f"  启动 scrcpy: {' '.join(scrcpy_args)}")
    try:
      scrcpy_proc = subprocess.Popen(scrcpy_args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
      time.sleep(wait)
      if scrcpy_proc.poll() is not None:
        err = scrcpy_proc.stderr.read(500).decode(errors='replace')
        print(f"  ❌ scrcpy 启动失败: {err[:200]}")
        return
      print(f"  ✅ scrcpy 运行中")
    except FileNotFoundError:
      print("  ❌ 找不到 scrcpy")
      return

  print(f"  开始 SCK 采集 5 秒...")
  mx, avg, has = capture_sck(5)
  print(f"  最大 RMS: {mx:.6f}")
  print(f"  平均 RMS: {avg:.6f}")
  print(f"  结果: {'✅ 有声音' if has else '❌ 无声音'}")

  if scrcpy_proc:
    scrcpy_proc.terminate()
    try:
      scrcpy_proc.wait(timeout=3)
    except:
      scrcpy_proc.kill()


def main():
  print("真机音频采集多方案诊断")
  print(f"设备: {DEVICE}")
  print(f"SCK 二进制: {SCK_BIN}")
  print(f"SCK 存在: {SCK_BIN.exists()}")

  if not SCK_BIN.exists():
    print("❌ SystemAudioDump 二进制不存在！")
    return

  # 方案 C: 纯 SCK（不启动 scrcpy，Mac 本身是否有声音）
  test_scheme("C: 纯 SCK（Mac 系统音频基准线）")

  # 方案 A: scrcpy output → SCK
  test_scheme("A: scrcpy output → SCK", [
    "scrcpy", "-s", DEVICE, "--no-video",
    "--audio-source=output", "--audio-buffer=50"
  ])

  # 方案 B: scrcpy mic → SCK
  test_scheme("B: scrcpy mic → SCK", [
    "scrcpy", "-s", DEVICE, "--no-video",
    "--audio-source=mic", "--audio-buffer=50"
  ])

  print(f"\n{'='*50}")
  print("  诊断完毕！")
  print(f"{'='*50}")
  print("\n结论：")
  print("  如果方案 C 有声音 → SCK 正常，问题在 scrcpy")
  print("  如果方案 A 无声音但 B 有 → FLAG_SECURE 封锁 output，需用 mic")
  print("  如果全部无声音 → SCK 权限未授权或 Mac 声音路由问题")


if __name__ == '__main__':
  main()
