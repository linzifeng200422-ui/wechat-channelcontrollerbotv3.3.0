import os
import random
import time
import sys
import logging

os.environ['PYTHONUNBUFFERED'] = '1'

# 拦截下 EasyOCR 否则会下载很久或挂起
import sys
from unittest.mock import MagicMock
sys.modules['easyocr'] = MagicMock()

from config.settings import AppConfig
from core.responder import Responder
from utils.logger import setup_logger

logger = setup_logger("core.responder")
logger.setLevel(logging.INFO)

# 为了测试快一点，固定部分配置
cfg = AppConfig.from_env()

class DummyADB:
    def is_alive(self): return True
    def press_back(self): pass
    def screenshot(self): return None
    def tap(self, x, y): pass
    def input_text(self, text): return True

print("=== 初始化打桩测试环境 ===")
resp = Responder(app_config=cfg, adb=DummyADB(), ocr_reader=MagicMock())
resp._last_reply_time = 0

print("\n" + "#"*60)
print("【场景 A】全部AI拟人策略关闭状态 (纯机器模式)")
print("#"*60)
resp._strategy_switches = {
    "cmd_echo": False, "emotion_follow": False, "screen_aware": False,
    "typo_humanize": False, "silence_skip": False, "dedup_memory": False, "jitter_delay": False
}
print("\n>>> 情境 1: 主播喊 '想要的家人们把1扣在公屏上'")
r1 = resp.generate_reply("User", "想要的家人们把1扣在公屏上", sales_stage="HOOK_RETENTION")
print(f"最终输出弹幕: {r1}")

print("\n>>> 情境 2: 连续发送同样的内容导致重复")
print("尝试发第一句...")
resp.send_reply(r1, "HOOK_RETENTION")
resp._last_reply_time = 0 # 重置冷却
print("不小心又想发同样的一句...")
resp.send_reply(r1, "HOOK_RETENTION") # 策略全关，这里会成功发出去！


print("\n\n" + "#"*60)
print("【场景 B】局部开启特色策略 (真实拟人模式)")
print("#"*60)

print("\n>>> 追加开启【策略7: 指令直通 (cmd_echo)】")
resp._strategy_switches["cmd_echo"] = True
print("主播再次喊 '把1扣在公屏上'")
r2 = resp.generate_reply("User", "把1扣在公屏上", sales_stage="HOOK_RETENTION")
print(f"最终输出弹幕: {r2}")

print("\n>>> 追加开启【策略3: 记忆拦截查重 (dedup_memory)】")
resp._strategy_switches["dedup_memory"] = True
resp._last_reply_time = 0
r3 = "这衣服真好看"
print(f"尝试发送第一句: '{r3}'")
resp.send_reply(r3, "VISUAL_PROOF")
resp._last_reply_time = 0
r4 = "这衣服真好看啊！"
print(f"尝试发送极其相似的第二句: '{r4}'")
resp.send_reply(r4, "VISUAL_PROOF") 


print("\n>>> 追加开启【策略2: 沉默跳过机制 (silence_skip)】")
resp._strategy_switches["silence_skip"] = True
resp._last_reply_time = 0
print(f"假装大模型想发一句: '刚好需要这个'")
resp.send_reply("刚好需要这个", "HOOK_RETENTION") 

print("\n>>> 追加开启【策略5: 仿生打字微扰 (typo_humanize)】")
resp._strategy_switches["typo_humanize"] = True
base_text = "确实很划算。"
print(f"大模型想发出严谨冷冰冰的句子 '{base_text}'，随机微扰3次结果：")
for i in range(3):
    out = resp._humanize(base_text)
    print(f"微扰方案 {i+1}: {out}")

print("\n测试执行完毕。")
