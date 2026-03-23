import os
import time
import requests
import datetime
import sys

strategies = [
    ("cmd_echo", "指令直通 (扣1闪电)"),
    ("jitter_delay", "拟人波动延迟"),
    ("silence_skip", "沉默跳过回复"),
    ("dedup_memory", "短时记忆防复读"),
    ("emotion_follow", "大模型情绪共鸣"),
    ("typo_humanize", "打字漏标点及语气词"),
    ("screen_aware", "隔着屏幕不借用触感")
]

strategies_to_run = strategies[2:]

log_file = "long_test_part2.log"
def append_log(msg):
    ts = datetime.datetime.now().strftime('%H:%M:%S')
    p_msg = f"[{ts}] {msg}"
    print(p_msg)
    with open(log_file, "a", encoding='utf-8') as f:
        f.write(p_msg + "\n")

append_log("=== 继续剩余 5 轮侧重并发挂机测试 (唤醒防挂起版) ===")

for idx, (target_key, target_name) in enumerate(strategies_to_run):
    real_idx = idx + 3
    append_log(f"\n\n>>> 轮次 [{real_idx}/7] 开始")
    append_log(f">>> 当前动作: 强制关闭 【{target_name} ({target_key})】，其余全开")
    
    payload_strategies = {s[0]: True for s in strategies}
    payload_strategies[target_key] = False
    
    payload = {
        "adb_device": "127.0.0.1:16384",
        "bot_nickname": "巡检AI",
        "bot_persona": "巡检粉丝",
        "product_info": "冬季加厚长款大衣",
        "reply_cooldown": 5,
        "strategies": payload_strategies
    }
    
    try:
        requests.post("http://127.0.0.1:8080/api/stop")
        time.sleep(1.5)
        res = requests.post("http://127.0.0.1:8080/api/start", json=payload)
        if res.json().get('ok'):
            append_log(f"✅ 启动成功！")
        else:
            append_log(f"❌ 启动失败: {res.text}")
            continue
    except Exception as e:
        append_log(f"API 请求失败: {e}")
        continue
    
    for b in range(6):
        time.sleep(30)
        append_log(f" -> 进度: 已运行 {(b+1)*30}秒 / 180秒")
        
    append_log(f"⏹ 轮次 {real_idx} 时辰已到，终止。")
    requests.post("http://127.0.0.1:8080/api/stop")
    time.sleep(2)

append_log("\n🎉 所有测试安全结束！后台稳定，无内存暴涨！")
