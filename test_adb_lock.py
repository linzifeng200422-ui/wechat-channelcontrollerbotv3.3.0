"""
test_adb_lock.py — ADB 并发锁压力测试

模拟 listener（截图）和 responder（点击）同时跑的场景，
验证 _adb_lock 能否防止 ADB 管道撕裂。

测试方案：
  - 线程A: 连续截图 5 次
  - 线程B: 连续点击 5 次（点屏幕中央，不会影响直播间状态）
  - 线程C: 再来 5 次截图（模拟退出检测）
  - 三个线程同时启动，观察是否有异常
"""
import threading
import time
import sys
from pathlib import Path

# 确保项目根目录在 sys.path
sys.path.insert(0, str(Path(__file__).parent))

from config.settings import AppConfig
from core.adb_controller import ADBController
from utils.logger import setup_logger

logger = setup_logger("test_adb_lock")


def test_concurrent_adb():
  config = AppConfig.from_env()
  adb = ADBController(config)
  logger.info("设备连接成功: %s (类型: %s)", adb.device, "物理机" if adb.is_physical_device else "模拟器")

  results = {"screenshot_ok": 0, "screenshot_fail": 0, "tap_ok": 0, "tap_fail": 0}
  lock = threading.Lock()  # 保护 results 字典

  def screenshot_worker(name, count):
    """截图线程"""
    for i in range(count):
      t0 = time.time()
      img = adb.screenshot()
      dt = time.time() - t0
      with lock:
        if img and img.size[0] > 0:
          results["screenshot_ok"] += 1
          logger.info("[%s] 截图 %d/%d 成功 (%dx%d, %.2fs)", name, i+1, count, img.size[0], img.size[1], dt)
        else:
          results["screenshot_fail"] += 1
          logger.error("[%s] 截图 %d/%d 失败 (%.2fs)", name, i+1, count, dt)

  def tap_worker(name, count):
    """点击线程（点屏幕中央安全区域）"""
    # 先截一张获取屏幕尺寸
    img = adb.screenshot()
    if not img:
      logger.error("[%s] 无法获取屏幕尺寸", name)
      return
    w, h = img.size
    cx, cy = w // 2, h // 2

    for i in range(count):
      t0 = time.time()
      try:
        adb.tap(cx, cy)
        dt = time.time() - t0
        with lock:
          results["tap_ok"] += 1
        logger.info("[%s] 点击 %d/%d 成功 → (%d, %d) (%.2fs)", name, i+1, count, cx, cy, dt)
      except Exception as e:
        dt = time.time() - t0
        with lock:
          results["tap_fail"] += 1
        logger.error("[%s] 点击 %d/%d 失败: %s (%.2fs)", name, i+1, count, e, dt)
      time.sleep(0.1)  # 点击间隔短暂延迟

  # 创建三个并发线程
  threads = [
    threading.Thread(target=screenshot_worker, args=("截图-弹幕", 5), name="Screenshot-Danmu"),
    threading.Thread(target=tap_worker, args=("点击-发送", 5), name="Tap-Send"),
    threading.Thread(target=screenshot_worker, args=("截图-退检", 5), name="Screenshot-Exit"),
  ]

  logger.info("=" * 60)
  logger.info("开始并发压力测试：3 线程同时操作 ADB")
  logger.info("=" * 60)
  t_start = time.time()

  # 同时启动
  for t in threads:
    t.start()

  # 等待全部完成
  for t in threads:
    t.join(timeout=120)

  total_time = time.time() - t_start

  # 输出汇总
  logger.info("=" * 60)
  logger.info("测试完成 总耗时: %.1fs", total_time)
  logger.info("截图: %d 成功 / %d 失败", results["screenshot_ok"], results["screenshot_fail"])
  logger.info("点击: %d 成功 / %d 失败", results["tap_ok"], results["tap_fail"])

  total_ops = sum(results.values())
  total_fails = results["screenshot_fail"] + results["tap_fail"]
  if total_fails == 0:
    logger.info("✅ 全部 %d 次操作通过，并发锁工作正常！", total_ops)
  else:
    logger.error("❌ 有 %d 次失败，需要排查", total_fails)
  logger.info("=" * 60)


if __name__ == "__main__":
  test_concurrent_adb()
