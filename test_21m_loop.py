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

log_file = "long_test.log"
with open(log_file, "w") as f:
    f.write(f"=== 开始 21 分钟实盘测试 ===")

def append_log(msg):
    # 用 UTF-8 强行写入解决编码问题
    ts = datetime.datetime.now().strftime('%H:%M:%S')
    p_msg = f"[{ts}] {msg}"
    print(p_msg)
    with open(log_file, "a", encoding='utf-8') as f:
        f.write(p_msg + "\n")

append_log("="*60)
append_log('【长测脚本】开始实施 7 组独立控制反向拔除测试')
append_log('要求：每轮只关闭 1 个特性，其余全开。单轮测试时长：3 分钟。')
append_log(f'预计总耗时：21 分钟。')
append_log("="*60)

for idx, (target_key, target_name) in enumerate(strategies):
    append_log(f"\n\n>>> 轮次 [{idx+1}/{len(strategies)}] 开始")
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
            append_log(f"✅ 控制接口同步成功，引擎开始工作！")
        else:
            append_log(f"❌ 启动失败: {res.text}")
            continue
    except Exception as e:
        append_log(f"API 请求失败: {e}")
        continue
    
    append_log("进入 3分钟 监测期 (允许拾音器录音或外部灌入)...")
    for b in range(6):
        time.sleep(30)
        append_log(f" -> 进度: 已运行 {(b+1)*30}秒 / 180秒")
        sys.stdout.flush()
        
    append_log(f"⏹ 轮次 {idx+1} 时辰已到，发送终止指令。")
    requests.post("http://127.0.0.1:8080/api/stop")
    time.sleep(2)

append_log("\n🎉 21 分钟全部 7 轮长测完毕！")
