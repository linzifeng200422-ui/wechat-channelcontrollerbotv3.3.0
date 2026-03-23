"""
responder.py — 基于 ADB + LLM 的微信视频号直播弹幕智能回复

发送流程（带验证）：
  1. OCR 定位「聊一聊」 → 点击 → 截图验证输入框弹出
  2. UIA2 剪贴板粘贴中文 → 检查返回值
  3. OCR 定位「发送」 → 点击 → 截图验证输入框消失
  OCR 定位失败时降级到配置的固定坐标
  失败自动重试 1 次
"""
import os
import time

import easyocr
import numpy as np
from openai import OpenAI

from config.settings import config
from core.adb_controller import ADBController
from utils.logger import setup_logger

logger = setup_logger(__name__)

# 截图比较时取屏幕底部 1/5 区域，键盘弹出/消失会导致该区域大幅变化
_BOTTOM_RATIO = 0.2
# 像素变化阈值：底部区域平均像素差 > 此值 → 认为界面发生了变化
_PIXEL_DIFF_THRESHOLD = 15


def _screen_changed(img_before, img_after, region_ratio=_BOTTOM_RATIO) -> bool:
  """
  比较两张截图的底部区域，判断界面是否发生了明显变化

  键盘弹出/消失、输入框出现/消失都会导致底部大面积像素变化
  """
  if img_before is None or img_after is None:
    return False
  try:
    arr1 = np.array(img_before)
    arr2 = np.array(img_after)
    # 取底部区域
    h = arr1.shape[0]
    y_start = int(h * (1 - region_ratio))
    crop1 = arr1[y_start:, :, :3].astype(float)
    crop2 = arr2[y_start:, :, :3].astype(float)
    # 尺寸不一致时跳过比较
    if crop1.shape != crop2.shape:
      return False
    diff = np.mean(np.abs(crop1 - crop2))
    logger.debug("底部区域像素差: %.1f (阈值 %d)", diff, _PIXEL_DIFF_THRESHOLD)
    return diff > _PIXEL_DIFF_THRESHOLD
  except Exception as e:
    logger.debug("截图比较异常: %s", e)
    return False


class Responder:
  """基于 ADB + LLM 的直播间智能弹幕回复"""

  def __init__(self, adb=None, ocr_reader=None):
    self.llm_key = config.LLM_API_KEY
    self.llm_base = config.LLM_API_BASE
    self.llm_model = config.LLM_MODEL
    self.persona = os.getenv(
      "BOT_PERSONA",
      "你是一个视频号直播间的热心粉丝买家，经常在直播间烘托气氛。"
      "你的回复要非常口语化、接地气，字数不要超过15个字。"
      "不要带有AI助手的特征。别人问价格你就说左下角，别人说好不好看你就往死里夸。"
    )
    self.cooldown = config.REPLY_COOLDOWN
    self._last_reply_time = 0.0
    self.adb = adb or ADBController()

    # OCR reader（与 DanmuListener 共享同一个实例避免重复加载模型）
    self._ocr = ocr_reader

    # 降级用固定坐标（OCR 找不到时使用）
    chat_pos = config.CHAT_BTN_POS.split(",")
    self._chat_btn_x = int(chat_pos[0])
    self._chat_btn_y = int(chat_pos[1])

    send_pos = config.SEND_BTN_POS.split(",")
    self._send_btn_x = int(send_pos[0])
    self._send_btn_y = int(send_pos[1])

    # 初始化 LLM
    self.client = None
    if self.llm_key and self.llm_key != "your_api_key_here":
      self.client = OpenAI(api_key=self.llm_key, base_url=self.llm_base)
      logger.info("已启用 LLM 智能回复 [%s]", self.llm_model)
    else:
      logger.warning("未配置 LLM API_KEY，使用本地规则引擎。")

  def generate_reply(self, username: str, message: str) -> str:
    """结合 LLM 人设生成智能回复"""
    logger.info("收到 [%s]: %s", username, message)

    # 1. LLM 智能回复
    if self.client:
      try:
        response = self.client.chat.completions.create(
          model=self.llm_model,
          messages=[
            {"role": "system", "content": self.persona},
            {"role": "user",
             "content": f"直播间用户 '{username}' 说：{message}\n简短回应（不带对方名字）："}
          ],
          max_tokens=30,
          temperature=0.8
        )
        reply = response.choices[0].message.content.strip()
        # 去掉可能的引号包裹
        reply = reply.strip('"\'""\u2018\u2019')
        logger.debug("LLM 回复: %s", reply)
        return reply
      except Exception as e:
        logger.error("LLM 调用失败，降级到本地规则: %s", e)

    # 2. 本地规则兜底
    return self._rule_based_reply(message)

  @staticmethod
  def _rule_based_reply(message: str) -> str:
    """锚定式规则引擎（LLM 降级兜底）"""
    # 1. 犹豫不决型 → 价值验证
    hesitate = [
      (["太贵", "贵了", "便宜", "性价比"], "贵有贵的道理 质量真的顶"),
      (["好用吗", "值不值", "值吗", "划算"], "自用推荐 真的超值"),
      (["别人家", "别家", "其他家"], "对比过你就知道 品质差很多"),
    ]
    # 2. 明确需求型 → 扫清障碍
    intent = [
      (["怎么卖", "多少钱", "价格", "几号链接"], "左下角看价格 今天最划算"),
      (["发什么快递", "快递", "包邮"], "顺丰包邮 下单就发"),
      (["发货", "什么时候", "多久到"], "拍了就发 一般隔天到"),
      (["有没有", "有XX", "有黑色", "有白色", "尺码"], "问主播 都有的亲"),
      (["怎么买", "怎么下单", "在哪买"], "点左下角链接直接拍"),
    ]
    # 3. 凑热闹型 → 拉入氛围
    vibe = [
      (["好看", "好不好", "怎么样", "漂亮"], "超好看！看看左下角更惊喜"),
      (["厉害", "666", "牛", "nb"], "绝了🔥 赶紧冲"),
      (["哈哈", "笑死", "可爱"], "太有趣了 留下来看看"),
    ]
    # 4. 质量/正品
    trust = [
      (["质量", "正品", "假的"], "放心买 品质杠杠的💯"),
    ]

    for group in [hesitate, intent, vibe, trust]:
      for keywords, reply in group:
        if any(kw in message for kw in keywords):
          logger.debug("规则匹配: %s", reply)
          return reply

    # 没匹配就不回，防止暴露
    return ""

  def _ensure_ocr(self):
    """惰性初始化 OCR reader（首次调用时才加载模型）"""
    if self._ocr is None:
      logger.info("初始化 EasyOCR（仅首次）...")
      self._ocr = easyocr.Reader(['ch_sim'], gpu=False, verbose=False)
    return self._ocr

  def _find_button_pos(self, img, keyword: str) -> tuple | None:
    """
    用 OCR 在截图上定位按钮文字的中心坐标

    适配任意分辨率：无论按钮在哪，OCR 都能找到
    返回 (x, y) 或 None
    """
    if img is None:
      return None
    try:
      reader = self._ensure_ocr()
      arr = np.array(img)
      results = reader.readtext(arr)
      for (bbox, text, conf) in results:
        if conf < 0.3:
          continue
        if keyword in text.strip():
          # bbox 是 4 个角的坐标 [[x1,y1],[x2,y1],[x2,y2],[x1,y2]]
          xs = [p[0] for p in bbox]
          ys = [p[1] for p in bbox]
          cx = int((min(xs) + max(xs)) / 2)
          cy = int((min(ys) + max(ys)) / 2)
          logger.debug("OCR 定位 '%s' → (%d, %d)", keyword, cx, cy)
          return (cx, cy)
    except Exception as e:
      logger.debug("OCR 定位 '%s' 失败: %s", keyword, e)
    return None

  def _do_send(self, reply_text: str) -> bool:
    """
    单次发送尝试，带每步验证

    优先通过 OCR 动态定位按钮（适配任意分辨率）
    OCR 定位失败时降级到配置的固定坐标
    """
    # 步骤 1: 截图保存基准
    img_before = self.adb.screenshot()

    # 步骤 2: 点击「聊一聊」— OCR 定位优先，失败降级到坐标
    chat_pos = self._find_button_pos(img_before, "聊一聊")
    if chat_pos:
      self.adb.tap(chat_pos[0], chat_pos[1])
    else:
      logger.debug("OCR 未找到「聊一聊」，降级到坐标 (%d,%d)",
                   self._chat_btn_x, self._chat_btn_y)
      self.adb.tap(self._chat_btn_x, self._chat_btn_y)
    time.sleep(1.2)  # 等键盘弹出

    # 步骤 3: 验证输入框是否弹出
    img_after_chat = self.adb.screenshot()
    if not _screen_changed(img_before, img_after_chat):
      logger.warning("⚠️ 点击「聊一聊」后界面无变化，输入框可能未弹出")
      return False

    # 步骤 4: 输入中文内容
    if not self.adb.input_text(reply_text):
      logger.warning("⚠️ input_text 返回失败")
      return False
    time.sleep(0.5)

    # 步骤 5: 点击「发送」— OCR 定位优先，失败降级到坐标
    img_with_input = self.adb.screenshot()
    send_pos = self._find_button_pos(img_with_input, "发送")
    if send_pos:
      self.adb.tap(send_pos[0], send_pos[1])
    else:
      logger.debug("OCR 未找到「发送」，降级到坐标 (%d,%d)",
                   self._send_btn_x, self._send_btn_y)
      self.adb.tap(self._send_btn_x, self._send_btn_y)
    time.sleep(1.0)

    # 步骤 6: 验证发送后输入框是否消失
    img_after_send = self.adb.screenshot()
    if not _screen_changed(img_with_input, img_after_send):
      logger.warning("⚠️ 点击「发送」后界面无变化，发送可能未生效")
      return False

    return True

  def send_reply(self, reply_text: str) -> bool:
    """通过 ADB 在直播间发送弹幕（带验证 + 重试）"""
    if not reply_text:
      return False

    # 冷却限速
    elapsed = time.time() - self._last_reply_time
    if elapsed < self.cooldown:
      logger.debug("冷却中，跳过（%.1fs / %ss）", elapsed, self.cooldown)
      return False

    logger.info("发送弹幕: %s", reply_text)

    # 最多尝试 2 次（初次 + 1 次重试）
    for attempt in range(2):
      if attempt > 0:
        logger.info("重试发送（第 %d 次）...", attempt)
        # 重试前先 BACK 恢复界面
        self.adb.press_back()
        time.sleep(0.8)

      try:
        if self._do_send(reply_text):
          self._last_reply_time = time.time()
          logger.info("✅ 弹幕发送成功（已验证）")
          return True
      except Exception as e:
        logger.error("发送异常: %s", str(e)[:120])

    # 所有尝试均失败
    logger.error("❌ 弹幕发送失败（已重试），放弃: %s", reply_text[:20])
    try:
      self.adb.press_back()
    except Exception:
      pass
    return False


if __name__ == '__main__':
  resp = Responder()
  test_reply = resp.generate_reply("TestUser", "怎么卖？")
  print(f"回复: {test_reply}")
  # result = resp.send_reply(test_reply)
  # print(f"发送结果: {result}")
