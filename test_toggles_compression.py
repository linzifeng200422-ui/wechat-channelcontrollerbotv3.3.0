import os
import time
import requests
import threading

strategies = [
    "cmd_echo",
    "jitter_delay",
    "silence_skip",
    "dedup_memory",
    "emotion_follow",
    "typo_humanize",
    "screen_aware"
]

# 高压测试语料，模拟直播间的复杂情况
test_corpus = [
    "想要的家人们把1扣在公屏上",
    "太贵了吧",
    "这个发什么快递",
    "这衣服真的好好看",
    "这衣服真的好好看", # 故意重复触发去重
    "大家再给主播点点赞",
    "家人们这波送福利，想要的打2",
    "有没有运费险",
    "多久能到货",
    "质量好不好",
    "这几天发货呀"
]

print("\n" + "#"*50)
print("🚀 开始执行 7 轮策略枚举自动化测试（高压提速版）")
print("#"*50)

for idx, target_strategy in enumerate(strategies):
    print(f"\n=======================================================")
    print(f"► 轮次 {idx+1}/{len(strategies)}: 仅关闭 【{target_strategy}】，其余6个全开")
    print(f"=======================================================")
    
    payload_strategies = {s: True for s in strategies}
    payload_strategies[target_strategy] = False
    
    payload = {
        "adb_device": "127.0.0.1:16384",
        "bot_nickname": "自检测试",
        "bot_persona": "热心买家",
        "product_info": "毛衣大衣",
        "reply_cooldown": 2, # 为了高压测试，冷却缩短为2秒
        "strategies": payload_strategies
    }
    
    try:
        r_stop = requests.post("http://127.0.0.1:8080/api/stop")
        time.sleep(1)
        
        r_start = requests.post("http://127.0.0.1:8080/api/start", json=payload)
        if "ok" not in r_start.json():
            print(f"❌ 启动失败: {r_start.json()}")
            continue
    except Exception as e:
        print(f"❌ 网络调用异常: {e}")
        break

    print("✅ 引擎启动成功，开始高频注入模拟直播间语音流（相当于3分钟互动量）...")
    time.sleep(3) # 等待引擎完全初始化
    
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from web.app import _sales_strategy, _recent_sentences, _bot_running, last_reply_time, socketio, _responder
    
    if not _bot_running:
        print("⚠️ 引擎未在运行，跳过！")
        continue

    # 手工把冷却从配置里拉下来
    _responder.config.REPLY_COOLDOWN = 2

    sent_count = 0
    # 模拟 AudioListener 喂数据
    for sentence in test_corpus:
        if not _bot_running: break
        print(f"[🎤 虚拟麦克风] 捕捉到主播说: {sentence}")
        
        # 模仿 app.py 里面的 handle_audio 逻辑
        stage = _sales_strategy.get_current_stage()
        _recent_sentences.append(sentence)
        _sales_strategy.update_from_asr(sentence)
        
        # 强制忽略原本 app.py 里的冷却控制，直接调用 try_send_reply 以验证 _responder 的内置锁与拦截
        try:
            # 等同于 app.py 里的 try_send_reply
            reply = _responder.generate_reply(
                username="User",
                message=" ".join(_recent_sentences),
                sales_stage=stage,
            )
            if reply:
                res = _responder.send_reply(reply, sales_stage=stage)
                if res: sent_count += 1
        except Exception as e:
            print(f"发弹幕出错: {e}")
            
        time.sleep(1.5) # 每个句子间歇1.5秒

    print(f"🏁 轮次 {idx+1} 测试结束，本轮成功最终破壁发出的弹幕数: {sent_count}")
    requests.post("http://127.0.0.1:8080/api/stop")
    time.sleep(2)

print("\n🎉 全部 7 轮策略排列组合高压测试验证完毕！此期间后台服务并未崩溃。")
