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
    print("加载 v2.2.1 配置文件...")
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
    
    # 强制关闭可能影响单点发送概率的策略
    if hasattr(resp, '_strategy_switches'):
        resp._strategy_switches["silence_skip"] = False
        resp._strategy_switches["jitter_delay"] = False
        resp._strategy_switches["dedup_memory"] = False

    msg = "想买"
    count = 3
    interval = 30
    print(f"开始测试 v2.2 发送功能 (共{count}次，每次间隔{interval}秒)...")
    print(f"设备类型: {'真机' if adb.is_physical_device else '模拟器'}")

    for i in range(count):
        print(f"\n{'='*50}")
        print(f"[{time.strftime('%X')}] 准备发送第 {i+1}/{count} 次: {msg}")
        
        success = resp._do_send(msg)
            
        print(f"[{time.strftime('%X')}] 发送完成，结果: {'✅ 成功' if success else '❌ 失败'}")
        
        if i < count - 1:
            print(f"休眠 {interval} 秒等待下一次...")
            time.sleep(interval)

    print(f"\n{'='*50}")
    print("测试完成。")

if __name__ == "__main__":
    main()
