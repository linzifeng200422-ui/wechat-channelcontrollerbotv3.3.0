"""
vibe_tracker.py — 情绪状态机（时间衰减滑动窗口）

从 AudioListener 的 SenseVoice 副通道接收情绪标签，
通过时间衰减权重投票出当前主导情绪，
并输出给 Responder 用于 Prompt 注入和 Temperature 动态调控。

架构位置: AudioListener → VibeTracker → Responder
"""
import time
import logging
from collections import deque

logger = logging.getLogger(__name__)

# 情绪 × 销售阶段 → 最终语气指令（二次校准映射表）
# key = (SenseVoice情绪, 销售阶段枚举名)
# value = (语气指令文本, temperature覆盖值 or None表示用默认)
_VIBE_STAGE_MAP = {
  # HAPPY 在不同阶段的含义不同
  ("HAPPY", "URGENCY_SCARCITY"):  ("极度紧迫兴奋，语气急促带感叹号", 0.82),
  ("HAPPY", "CALL_TO_ACTION"):    ("热烈催促倒数中，跟着喊冲", 0.82),
  ("HAPPY", "HOOK_RETENTION"):    ("轻松愉快闲聊暖场", 0.75),
  ("HAPPY", "ENGAGEMENT_TAGGING"):("积极热情互动", 0.78),
  ("HAPPY", "BONUS_STACKING"):    ("惊喜连连，赠品太值了", 0.80),

  # ANGRY 在直播间通常不是真生气，而是焦急/催促
  ("ANGRY", "CALL_TO_ACTION"):    ("焦急催促逼单，同频共振", 0.78),
  ("ANGRY", "URGENCY_SCARCITY"):  ("紧迫感爆棚，制造恐慌氛围", 0.80),
  ("ANGRY", "PAIN_POINT"):        ("共情痛点，义愤填膺", 0.72),

  # SAD 在直播间比较少见，可能是讲故事/煽情
  ("SAD", "PAIN_POINT"):          ("共情安抚，感同身受", 0.65),
  ("SAD", "RISK_REVERSAL"):       ("温柔安抚，打消顾虑", 0.62),

  # NEUTRAL 保持正常
  ("NEUTRAL", "PAIN_POINT"):      ("冷静理性分析，客观提问", 0.68),
}

# 默认 Temperature 映射（无阶段特化时使用）
_DEFAULT_TEMP_MAP = {
  "HAPPY":   0.80,
  "ANGRY":   0.75,
  "SAD":     0.62,
  "NEUTRAL": 0.70,
}

# 默认语气指令（无阶段特化时使用）
_DEFAULT_VIBE_PROMPT = {
  "HAPPY":   "主播此刻语气非常兴奋热情，你的弹幕也要带感叹号和语气词（啊！绝了！太好了吧！），跟她同频共振",
  "ANGRY":   "主播此刻语速很快、情绪急促，你要配合这种紧迫感（快快快！不买就没了！）",
  "SAD":     "主播此刻语气低沉伤感，你要温柔共情（唉确实不容易、心疼主播）",
  "NEUTRAL": "主播此刻语气平缓正常推流，你正常理性交流即可",
}


class VibeTracker:
  """
  情绪状态机 — 时间衰减滑动窗口

  核心逻辑：
  1. 接收 SenseVoice 输出的情绪标签（每 3-5 秒一次）
  2. 维护最近 5 次的情绪记录
  3. 用时间衰减权重投票：最新的权重 1.0，最老的 0.2
  4. 输出当前主导情绪 + 对应的 Prompt 指令和 Temperature
  """

  def __init__(self, window_size: int = 5):
    self._history = deque(maxlen=window_size)
    # 衰减权重：最老 → 最新
    self._decay_weights = [0.2, 0.4, 0.6, 0.8, 1.0]
    self._last_update_time = 0.0

  def update(self, emotion: str):
    """接收一次情绪标签更新"""
    valid = {"HAPPY", "SAD", "ANGRY", "NEUTRAL"}
    if emotion not in valid:
      emotion = "NEUTRAL"
    self._history.append(emotion)
    self._last_update_time = time.time()
    logger.debug("VibeTracker 更新: %s → 历史=%s", emotion, list(self._history))

  def get_vibe(self) -> str:
    """获取当前主导情绪（时间衰减加权投票）"""
    if not self._history:
      return "NEUTRAL"

    # 如果超过 60 秒没更新，认为主播情绪已不可知，回退 NEUTRAL
    if time.time() - self._last_update_time > 60:
      return "NEUTRAL"

    weights = {"HAPPY": 0.0, "SAD": 0.0, "ANGRY": 0.0, "NEUTRAL": 0.0}
    history_list = list(self._history)
    n = len(history_list)

    for i, emo in enumerate(history_list):
      # 取末尾 N 个权重，保证最新的权重最大
      w_idx = len(self._decay_weights) - n + i
      w = self._decay_weights[max(0, w_idx)]
      weights[emo] = weights.get(emo, 0.0) + w

    result = max(weights, key=weights.get)
    return result

  def get_vibe_prompt(self, sales_stage: str = "") -> tuple:
    """
    获取情绪注入指令和动态 Temperature

    Returns:
      (vibe_instruction: str, temperature: float)
    """
    vibe = self.get_vibe()

    # 优先查找「情绪×阶段」精确映射
    key = (vibe, sales_stage)
    if key in _VIBE_STAGE_MAP:
      instruction, temp = _VIBE_STAGE_MAP[key]
      logger.debug("VibeTracker 精确匹配: %s → temp=%.2f", key, temp)
      return instruction, temp

    # 降级到默认映射
    instruction = _DEFAULT_VIBE_PROMPT.get(vibe, _DEFAULT_VIBE_PROMPT["NEUTRAL"])
    temp = _DEFAULT_TEMP_MAP.get(vibe, 0.70)
    logger.debug("VibeTracker 默认匹配: vibe=%s → temp=%.2f", vibe, temp)
    return instruction, temp

  def get_info(self) -> dict:
    """返回当前状态信息（供 WebSocket 推送给前端）"""
    return {
      "current_vibe": self.get_vibe(),
      "history": list(self._history),
      "last_update": self._last_update_time,
    }


if __name__ == '__main__':
  # 独立调试入口
  logging.basicConfig(level=logging.DEBUG)
  vt = VibeTracker()

  # 模拟情绪流
  for emo in ["NEUTRAL", "HAPPY", "HAPPY", "ANGRY", "HAPPY"]:
    vt.update(emo)

  print(f"当前情绪: {vt.get_vibe()}")
  print(f"信息: {vt.get_info()}")

  # 测试不同阶段的指令
  for stage in ["HOOK_RETENTION", "URGENCY_SCARCITY", "PAIN_POINT"]:
    inst, temp = vt.get_vibe_prompt(stage)
    print(f"  阶段 {stage}: temp={temp:.2f}, 指令={inst[:30]}...")
