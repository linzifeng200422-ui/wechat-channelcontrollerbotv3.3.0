"""
test_send_3x.py — 连续发送3次"想买"，每次间隔10秒
用于验证 _do_send 发送逻辑是否稳定可靠
"""
import time
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from core.adb_controller import ADBController
from core.responder import Responder
from config.settings import AppConfig
from utils.logger import setup_logger

logger = setup_logger("test_send_3x")

def main():
  cfg = AppConfig.from_env()
  adb = ADBController(cfg)
  resp = Responder(app_config=cfg, adb=adb)

  # 强制跳过冷却和沉默概率，直接调用底层 _do_send
  text = "想买"
  total = 3
  interval = 10

  for i in range(1, total + 1):
    logger.info("=" * 40)
    logger.info("第 %d/%d 次发送: '%s'", i, total, text)
    logger.info("=" * 40)

    try:
      ok = resp._do_send(text)
      if ok:
        logger.info("✅ 第 %d 次发送成功", i)
      else:
        logger.error("❌ 第 %d 次发送失败", i)
    except Exception as e:
      logger.error("❌ 第 %d 次发送异常: %s", i, e)

    if i < total:
      logger.info("等待 %d 秒后发送下一条...", interval)
      time.sleep(interval)

  logger.info("测试结束")


if __name__ == '__main__':
  main()
