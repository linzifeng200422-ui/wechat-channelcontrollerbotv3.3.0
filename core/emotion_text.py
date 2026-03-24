"""
emotion_text.py — 向后兼容的情绪标签字符串

继承 str，附加 .emotion 属性。
老代码把它当普通字符串用完全不报错，新代码通过 getattr 取情绪标签。

用法:
  text = EmotionText("好开心啊", "HAPPY")
  print(text)           # "好开心啊"
  print(text.emotion)   # "HAPPY"
  isinstance(text, str) # True
"""


class EmotionText(str):
  """带情绪标签的字符串子类，完全兼容 str 接口"""

  # 合法情绪枚举（SenseVoice 输出 + 默认值）
  # EMO_UNKNOWN = SenseVoice 对非语音/不确定内容的标签，等效 NEUTRAL
  VALID_EMOTIONS = {"HAPPY", "SAD", "ANGRY", "NEUTRAL", "EMO_UNKNOWN"}

  def __new__(cls, text, emotion="NEUTRAL"):
    obj = str.__new__(cls, text)
    # 校验情绪标签合法性，非法值降级为 NEUTRAL
    obj.emotion = emotion if emotion in cls.VALID_EMOTIONS else "NEUTRAL"
    return obj

  def __repr__(self):
    return f"EmotionText({str.__repr__(self)}, emotion={self.emotion!r})"


if __name__ == '__main__':
  # 独立调试入口
  t = EmotionText("主播好厉害", "HAPPY")
  print(f"text={t}, type={type(t).__name__}, emotion={t.emotion}")
  print(f"isinstance(str)={isinstance(t, str)}")
  print(f"len={len(t)}, upper={t.upper()}")

  # 非法情绪降级
  t2 = EmotionText("测试", "UNKNOWN_EMOTION")
  print(f"非法情绪降级: emotion={t2.emotion}")
