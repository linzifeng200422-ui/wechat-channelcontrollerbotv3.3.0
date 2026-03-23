import os
import time
import logging
from config.settings import AppConfig
from core.responder import Responder
from core.adb_controller import ADBController
from utils.logger import setup_logger

logger = setup_logger("core.responder")
logger.setLevel(logging.INFO)

cfg = AppConfig.from_env()

print("====================================")
print("正在连接并初始化模拟器(ADB)... 请确保停留在微信视频号直播间")
print("====================================")
try:
    adb = ADBController(cfg)
    if not adb.is_alive():
        print("❌ 模拟器连接失败，请检查 ADB_DEVICE 配置！")
        exit(1)
except Exception as e:
    print(f"❌ 初始化 ADB 异常: {e}")
    exit(1)

# 初始化 Responder
import easyocr
print("正在加载 EasyOCR 用于屏幕找图，请稍候...")
ocr = easyocr.Reader(['ch_sim'], gpu=False, verbose=False)
resp = Responder(app_config=cfg, adb=adb, ocr_reader=ocr)

print("\n\n" + ">"*40)
print("实操 1：【全关模式】 (大模型标准回复，不被任何拟人逻辑干预)")
resp._strategy_switches = {
    "cmd_echo": False, "emotion_follow": False, "screen_aware": False,
    "typo_humanize": False, "silence_skip": False, "dedup_memory": False, "jitter_delay": False
}
resp._last_reply_time = 0

print("收到指令 '想要的扣1'...")
text1 = resp.generate_reply("User", "想要的家人们扣1！", sales_stage="HOOK_RETENTION")
print(f"-> 准备发送: 【{text1}】")
resp.send_reply(text1)

print("\n正在冷却 5 秒钟...")
time.sleep(5)


print("\n\n" + ">"*40)
print("实操 2：开启【⚡ 指令直通 (cmd_echo)】")
resp._strategy_switches["cmd_echo"] = True
resp._last_reply_time = 0

print("收到指令 '这波送福利，想要的打6'...")
text2 = resp.generate_reply("User", "想要的打6", sales_stage="HOOK_RETENTION")
print(f"-> 不调大模型，正则闪电捕获，准备发送: 【{text2}】")
resp.send_reply(text2)

print("\n正在冷却 5 秒钟...")
time.sleep(5)


print("\n\n" + ">"*40)
print("实操 3：叠加开启【⌨️ 仿生打字微扰 (typo_humanize)】")
resp._strategy_switches["typo_humanize"] = True
resp._last_reply_time = 0

base_text = "确实很划算。"
import random
old_rand = random.random
random.random = lambda: 0.1  # 强制 100% 触发微扰
text3 = resp._humanize(base_text)
random.random = old_rand

print(f"-> 大模型本想发严谨定式的【{base_text}】")
print(f"-> 微扰系统介入后，准备发送变形体: 【{text3}】")
resp.send_reply(text3)


print("\n\n" + "="*50)
print("实操演示结束！请在模拟器上查看是不是连续发出了上述3句弹幕日志！")
print("==================================================")
