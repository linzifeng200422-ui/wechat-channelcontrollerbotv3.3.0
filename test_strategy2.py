import os
import random
import time
import sys
import logging

os.environ['PYTHONUNBUFFERED'] = '1'

import sys
from unittest.mock import MagicMock
sys.modules['easyocr'] = MagicMock()

from config.settings import AppConfig
from core.responder import Responder
from utils.logger import setup_logger

logger = setup_logger("core.responder")
logger.setLevel(logging.INFO)

cfg = AppConfig.from_env()

class DummyADB:
    def is_alive(self): return True
    def press_back(self): pass
    def screenshot(self): return None
    def tap(self, x, y): pass
    def input_text(self, text): return True

# 拦截底层 _do_send 防止真 sleep 测试太慢
def fake_do_send(self, reply_text):
    return True

Responder._do_send = fake_do_send

resp = Responder(app_config=cfg, adb=DummyADB(), ocr_reader=MagicMock())

print("\n" + "="*70)
print("【场景 A】原生/全关模式：完全关闭所有特色拟人功能")
print("="*70)
resp._strategy_switches = {
    "cmd_echo": False, "emotion_follow": False, "screen_aware": False,
    "typo_humanize": False, "silence_skip": False, "dedup_memory": False, "jitter_delay": False
}

print("\n1. 遇到主播大喊 '想要的扣1'")
r1 = resp.generate_reply("User", "想要的扣1", sales_stage="HOOK_RETENTION")
print(f"大模型慢悠悠回复了: '{r1}'")
resp.send_reply(r1, "HOOK_RETENTION")

print("\n2. 我们尝试连续发 '这衣服真好看' (因为关闭了去重，所以肯定能发出去)")
resp._last_reply_time = 0
resp.send_reply("这衣服真好看", "HOOK_RETENTION")
resp._last_reply_time = 0
resp.send_reply("这衣服真好看", "HOOK_RETENTION")


print("\n\n" + "="*70)
print("【场景 B】局部特征开启模式：展示各个模块的独立生命力")
print("="*70)

print("\n>>> 开启特征 1：【雷霆直通 (cmd_echo=True)】")
resp._strategy_switches["cmd_echo"] = True
r2 = resp.generate_reply("User", "想要的扣1", sales_stage="HOOK_RETENTION")
print(f"系统不经过模型，闪电回复扣字: '{r2}'")

print("\n>>> 开启特征 2：【记忆查重 (dedup_memory=True)】")
resp._strategy_switches["dedup_memory"] = True
resp._last_reply_time = 0
print("刚发完一句 '这衣服真好看看着很高级'")
resp.send_reply("这衣服真好看看着很高级", "HOOK_RETENTION")
resp._last_reply_time = 0
print("系统再次试图发极度相似的话 '这衣服真好看呀很高级！'")
success = resp.send_reply("这衣服真好看呀很高级！", "HOOK_RETENTION")
print(f"-> 拦截结果有效性: {not success}")


print("\n>>> 开启特征 3：【强行打字微扰 (typo_humanize=True) 测试10次】")
resp._strategy_switches["typo_humanize"] = True
base_str = "性价比确实高。"
# 强制覆盖内部的 random 生成让他 100% 能走到人化分支
old_rand = random.random
random.random = lambda: 0.1 # 绝对触发 < 0.15 的逻辑
print("原本工整的机器口吻: '%s'" % base_str)
for i in range(3):
    print(f"拟人微扰版 {i+1}: {resp._humanize(base_str)}")
random.random = old_rand # 恢复

print("\n>>> 开启特征 4：【沉默机制 (silence_skip=True) 高压重估】")
resp._strategy_switches["silence_skip"] = True
# 我们暴力调100%静音
from core.responder import _STAGE_SKIP_PROB
_STAGE_SKIP_PROB["HOOK_RETENTION"] = 1.0 
resp._last_reply_time = 0
print(f"模拟发一条：'不错'")
resp.send_reply("不错", "HOOK_RETENTION")

