"""
test_send_visual.py — 可视化调试发送流程

每一步操作前后都截图并标注点击位置（画红圈+红十字线），保存到 /tmp/send_debug/ 目录
方便肉眼查看程序到底在点哪里、键盘有没有弹出、文字有没有输入成功

用法：
  venv/bin/python test_send_visual.py
"""
import sys
import os
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

os.environ.setdefault("ADB_DEVICE", "R5CW22R0Y7V")

from PIL import Image, ImageDraw, ImageFont
from core.adb_controller import ADBController
from core.responder import Responder, _screen_changed
from config.settings import AppConfig
from utils.logger import setup_logger

logger = setup_logger("test_send_visual")

# 截图保存目录
DEBUG_DIR = Path("/tmp/send_debug")
DEBUG_DIR.mkdir(exist_ok=True)

_step = 0

def save_screenshot(adb: ADBController, label: str, tap_pos=None) -> Image.Image:
  """截图、标注点击位置、保存"""
  global _step
  _step += 1
  img = adb.screenshot()
  if img is None:
    logger.error("步骤 %d [%s]: 截图失败", _step, label)
    return None

  # 画点击位置标注
  if tap_pos:
    draw = ImageDraw.Draw(img)
    x, y = tap_pos
    r = 40  # 红圈半径
    # 画十字线
    draw.line([(x - r*2, y), (x + r*2, y)], fill="red", width=5)
    draw.line([(x, y - r*2), (x, y + r*2)], fill="red", width=5)
    # 画圆圈
    draw.ellipse([(x - r, y - r), (x + r, y + r)], outline="red", width=5)
    # 标注坐标文字
    try:
      draw.text((x + r + 10, y - 20), f"({x},{y})", fill="red")
    except Exception:
      pass

  # 保存
  fname = f"{_step:02d}_{label}.png"
  fpath = DEBUG_DIR / fname
  img.save(str(fpath))
  logger.info("📸 步骤 %d [%s] 截图已保存: %s (分辨率: %s)", _step, label, fpath, img.size)
  return img


def main():
  print("=" * 60)
  print("  可视化调试发送流程 — 发送「想买」")
  print(f"  截图保存目录: {DEBUG_DIR}")
  print("=" * 60)

  # 清理旧截图
  for f in DEBUG_DIR.glob("*.png"):
    f.unlink()
  logger.info("已清理旧截图")

  cfg = AppConfig.from_env()
  adb = ADBController(cfg)
  resp = Responder(app_config=cfg, adb=adb)

  text = "想买"

  # ========== 步骤 1: 截图基准 ==========
  logger.info("=" * 40)
  logger.info("步骤 1: 截图保存基准（点击聊一聊前）")
  logger.info("=" * 40)
  img_before = save_screenshot(adb, "01_基准_点击聊一聊前")

  # ========== 步骤 2: 定位「聊一聊」按钮 ==========
  logger.info("=" * 40)
  logger.info("步骤 2: 定位「聊一聊」按钮")
  logger.info("=" * 40)
  chat_keywords = ["聊一聊", "说点什么", "参与讨论", "写评论"]
  chat_pos = resp._find_button_cached_or_ocr(chat_keywords, img_before)
  if chat_pos:
    logger.info("✅ 「聊一聊」定位成功: (%d, %d) [缓存/OCR]", chat_pos[0], chat_pos[1])
  else:
    # 降级到配置坐标
    parts = cfg.CHAT_BTN_POS.split(",")
    chat_pos = (int(parts[0]), int(parts[1]))
    logger.warning("⚠️ OCR 未找到「聊一聊」，使用配置坐标: (%d, %d)", chat_pos[0], chat_pos[1])

  # 在截图上标注要点击的位置
  save_screenshot(adb, "02_标注聊一聊位置", tap_pos=chat_pos)

  # ========== 步骤 3: 点击「聊一聊」 ==========
  logger.info("=" * 40)
  logger.info("步骤 3: 点击「聊一聊」→ (%d, %d)", chat_pos[0], chat_pos[1])
  logger.info("=" * 40)
  adb.tap(chat_pos[0], chat_pos[1])
  logger.info("已执行 tap")
  time.sleep(1.5)  # 等键盘弹出

  img_after_chat = save_screenshot(adb, "03_点击聊一聊后_等待键盘弹出")

  # 验证界面是否变化
  changed = _screen_changed(img_before, img_after_chat)
  logger.info("界面变化检测: %s", "✅ 有变化（键盘可能已弹出）" if changed else "❌ 无变化（输入框可能未弹出）")

  if not changed:
    logger.warning("⚠️ 界面无变化，可能需要调整「聊一聊」坐标")
    # 不退出，继续走完流程看截图
    
  # ========== 步骤 4: 输入文字 ==========
  logger.info("=" * 40)
  logger.info("步骤 4: 通过 UIA2 剪贴板输入文字: '%s'", text)
  logger.info("=" * 40)
  ok = adb.input_text(text)
  logger.info("input_text 返回: %s", ok)
  time.sleep(0.8)

  save_screenshot(adb, "04_输入文字后")

  # ========== 步骤 5: 定位「发送」按钮 ==========
  logger.info("=" * 40)
  logger.info("步骤 5: 定位「发送」按钮")
  logger.info("=" * 40)
  img_with_input = adb.screenshot()
  send_keywords = ["发送", "发表"]
  send_pos = resp._find_button_cached_or_ocr(send_keywords, img_with_input)
  if send_pos:
    logger.info("✅ 「发送」定位成功: (%d, %d) [缓存/OCR]", send_pos[0], send_pos[1])
  else:
    parts = cfg.SEND_BTN_POS.split(",")
    send_pos = (int(parts[0]), int(parts[1]))
    logger.warning("⚠️ OCR 未找到「发送」，使用配置坐标: (%d, %d)", send_pos[0], send_pos[1])

  save_screenshot(adb, "05_标注发送位置", tap_pos=send_pos)

  # ========== 步骤 6: 点击「发送」 ==========
  logger.info("=" * 40)
  logger.info("步骤 6: 点击「发送」→ (%d, %d)", send_pos[0], send_pos[1])
  logger.info("=" * 40)
  adb.tap(send_pos[0], send_pos[1])
  logger.info("已执行 tap")
  time.sleep(1.5)

  save_screenshot(adb, "06_点击发送后")

  # ========== 步骤 7: 防御性 BACK ==========
  logger.info("=" * 40)
  logger.info("步骤 7: 防御性 BACK 收起键盘")
  logger.info("=" * 40)
  adb.press_back()
  time.sleep(0.8)

  img_final = save_screenshot(adb, "07_BACK后_最终状态")

  # 最终对比
  final_changed = _screen_changed(img_before, img_final)
  logger.info("最终界面 vs 基准: %s", "有变化" if final_changed else "无变化")

  print()
  print("=" * 60)
  print(f"  ✅ 全部步骤完成！截图保存在: {DEBUG_DIR}")
  print(f"  共保存 {_step} 张截图，请查看每一步的操作效果")
  print("=" * 60)
  print()
  # 列出所有截图
  for f in sorted(DEBUG_DIR.glob("*.png")):
    print(f"  📸 {f.name}")


if __name__ == '__main__':
  main()
