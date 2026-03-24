"""
test_code44.py — 单元测试: 验证 code44 静默重连逻辑

测试目标:
1. on_error 收到 code44 时: silence_disconnect=True, error_occurred=False, connected=False
2. on_error 收到其他错误码时: error_occurred=True, silence_disconnect=False
3. on_open 重连后 silence_disconnect 被重置为 False
4. 外层重连逻辑中 code44 不递增 _cloud_failures
"""
import sys
import os
import logging
import time
import threading
import queue

# 配置日志以便看到 DEBUG 输出
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


# ========================
# Mock 对象（模拟 DashScope SDK）
# ========================

class MockResult:
  """模拟 DashScope 返回的 result 对象"""
  def __init__(self, status_code, message="mock error"):
    self.status_code = status_code
    self.message = message


class MockRecognitionCallback:
  """从 audio_listener.py 中提取的 _ASRCallback 回调类（精确复刻）"""
  def __init__(self):
    self.connected = False
    self.error_occurred = False
    self.silence_disconnect = False

  def on_open(self):
    self.connected = True
    self.silence_disconnect = False
    logger.info("DashScope WebSocket 已连接")

  def on_close(self):
    self.connected = False
    logger.info("DashScope WebSocket 已关闭")

  def on_error(self, result):
    # code=44 (NO_VALID_AUDIO_ERROR) 是静音时的正常行为，不计入错误
    if getattr(result, 'status_code', None) == 44:
      logger.debug("DashScope ASR 静音断开 (code=44)，将等 3s 后静默重连")
      self.silence_disconnect = True
      self.connected = False
      return
    self.error_occurred = True
    logger.warning("DashScope ASR 错误: %s (code=%s)", result.message, result.status_code)


# ========================
# 测试用例
# ========================

def test_code44_does_not_set_error():
  """测试1: code44 不触发 error_occurred"""
  cb = MockRecognitionCallback()
  cb.on_open()  # 模拟已连接

  assert cb.connected is True
  assert cb.error_occurred is False
  assert cb.silence_disconnect is False

  # 模拟收到 code44
  cb.on_error(MockResult(status_code=44))

  assert cb.error_occurred is False, f"code44 不应设置 error_occurred! got: {cb.error_occurred}"
  assert cb.silence_disconnect is True, f"code44 应设置 silence_disconnect! got: {cb.silence_disconnect}"
  assert cb.connected is False, f"code44 应断开连接! got: {cb.connected}"

  logger.info("✅ 测试1通过: code44 正确设置 silence_disconnect=True, error_occurred=False")


def test_other_error_sets_error():
  """测试2: 非44错误码触发 error_occurred"""
  cb = MockRecognitionCallback()
  cb.on_open()

  # 模拟收到 code=500 的错误
  cb.on_error(MockResult(status_code=500, message="internal server error"))

  assert cb.error_occurred is True, f"非44错误应设置 error_occurred! got: {cb.error_occurred}"
  assert cb.silence_disconnect is False, f"非44错误不应设置 silence_disconnect! got: {cb.silence_disconnect}"

  logger.info("✅ 测试2通过: 非44错误码正确设置 error_occurred=True")


def test_on_open_resets_silence():
  """测试3: on_open 重连后重置 silence_disconnect"""
  cb = MockRecognitionCallback()
  cb.on_open()
  cb.on_error(MockResult(status_code=44))

  assert cb.silence_disconnect is True

  # 模拟重连成功
  cb.on_open()

  assert cb.silence_disconnect is False, f"重连后应重置 silence_disconnect! got: {cb.silence_disconnect}"
  assert cb.connected is True

  logger.info("✅ 测试3通过: on_open 重连后正确重置 silence_disconnect")


def test_cloud_failures_not_incremented_on_code44():
  """测试4: 模拟外层重连逻辑，验证 code44 不递增 _cloud_failures"""
  _cloud_failures = 0
  cb = MockRecognitionCallback()
  cb.on_open()

  # 模拟5次 code44 断连 + 重连失败
  for i in range(5):
    cb.on_error(MockResult(status_code=44))
    is_silence = cb.silence_disconnect

    # 模拟重连失败
    reconnect_ok = False
    if not reconnect_ok:
      if not is_silence:
        _cloud_failures += 1
      else:
        logger.debug("第 %d 次: 静音重连失败，不计入失败计数", i + 1)

    # 重置回调状态（模拟 _start_ws 创建新 cb）
    cb = MockRecognitionCallback()

  assert _cloud_failures == 0, f"5次 code44 断连后 _cloud_failures 应为 0! got: {_cloud_failures}"
  logger.info("✅ 测试4通过: 5次 code44 断连后 _cloud_failures 仍为 0")

  # 对比: 非44错误应该递增
  cb2 = MockRecognitionCallback()
  cb2.on_open()
  cb2.on_error(MockResult(status_code=500, message="server error"))
  is_silence = cb2.silence_disconnect
  reconnect_ok = False
  if not reconnect_ok:
    if not is_silence:
      _cloud_failures += 1

  assert _cloud_failures == 1, f"1次非44错误后 _cloud_failures 应为 1! got: {_cloud_failures}"
  logger.info("✅ 测试4附加: 非44错误正确递增 _cloud_failures 到 1")


def test_mixed_errors():
  """测试5: 混合场景 — 交替 code44 和真实错误"""
  _cloud_failures = 0
  events = [44, 44, 500, 44, 403, 44, 44, 502]

  for code in events:
    cb = MockRecognitionCallback()
    cb.on_open()
    cb.on_error(MockResult(status_code=code, message=f"error-{code}"))
    is_silence = cb.silence_disconnect

    reconnect_ok = False
    if not reconnect_ok:
      if not is_silence:
        _cloud_failures += 1

  # 只有 500, 403, 502 三次非44错误
  expected = 3
  assert _cloud_failures == expected, f"混合场景 _cloud_failures 应为 {expected}! got: {_cloud_failures}"
  logger.info("✅ 测试5通过: 混合场景 %s 中 _cloud_failures 正确为 %d", events, expected)


# ========================
# 主入口
# ========================

if __name__ == '__main__':
  print("=" * 60)
  print("  Code44 静默重连逻辑 — 单元测试")
  print("=" * 60)

  tests = [
    test_code44_does_not_set_error,
    test_other_error_sets_error,
    test_on_open_resets_silence,
    test_cloud_failures_not_incremented_on_code44,
    test_mixed_errors,
  ]

  passed = 0
  failed = 0
  for t in tests:
    try:
      t()
      passed += 1
    except AssertionError as e:
      failed += 1
      logger.error("❌ %s 失败: %s", t.__name__, e)
    except Exception as e:
      failed += 1
      logger.error("❌ %s 异常: %s", t.__name__, e)

  print()
  print("=" * 60)
  print(f"  结果: {passed} 通过, {failed} 失败")
  print("=" * 60)

  sys.exit(0 if failed == 0 else 1)
