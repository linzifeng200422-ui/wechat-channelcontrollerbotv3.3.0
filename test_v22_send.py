import time
import os
import sys

# 添加当前目录到 sys.path，保证 config、core 模块正常导入
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

try:
    from config.settings import AppConfig
    from core.adb_controller import ADBController
    from core.responder import Responder
except ImportError as e:
    print(f"导入模块失败: {e}")
    sys.exit(1)

def main():
    print("加载 v2.2 配置文件...")
    config = AppConfig.from_env()
    print("正在连接 ADB...")
    try:
        adb = ADBController(config)
    except ConnectionError as e:
        print(f"❌ {e}\nADB 未连接或设备离线，请先确保 MuMu 运行并连接 ADB。")
        return
    except Exception as e:
        print(f"初始化 ADBController 失败: {e}")
        return
        
    if not adb.is_alive():
        print("ADB 未连接或设备离线，请先确保 MuMu 运行并连接 ADB。")
        return

    resp = Responder(app_config=config, adb=adb)
    
    # 强制关闭可能影响单点发送概率的配置
    if hasattr(resp, '_strategy_switches'):
        resp._strategy_switches["silence_skip"] = False
        resp._strategy_switches["jitter_delay"] = False
        resp._strategy_switches["dedup_memory"] = False

    print("开始测试 v2.2 发送功能 (共3次，每次间隔10秒)...")
    for i in range(3):
        print(f"\n[{time.strftime('%X')}] 准备发送第 {i+1} 次: 想买")
        
        # 尝试调用 _do_send，如果 v2.2 做了重构（比如 send_reply 内有变动），我们需要适配
        if hasattr(resp, '_do_send'):
            success = resp._do_send("想买")
        else:
            # 备用方案：通过 send_reply 并且跳过冷却
            resp._last_reply_time = 0
            success = resp.send_reply("想买", sales_stage="CALL_TO_ACTION")
            
        print(f"[{time.strftime('%X')}] 发送完成，结果 (True=成功): {success}")
        
        if i < 2:
            print("休眠 10 秒等待下一次...")
            time.sleep(10)

if __name__ == "__main__":
    main()
