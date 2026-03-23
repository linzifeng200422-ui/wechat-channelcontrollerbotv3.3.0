import time
import os
import sys

# 添加 v2.1 目录到 sys.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from config.settings import AppConfig
    from core.adb_controller import ADBController
    from core.responder import Responder
except ImportError as e:
    print(f"导入模块失败: {e}")
    sys.exit(1)

def main():
    print("===== v2.1 mumu 发送测试 =====")
    print("加载 v2.1 配置文件...")
    config = AppConfig.from_env()
    print("正在连接 ADB...")
    try:
        adb = ADBController(config)
    except ConnectionError as e:
        print(f"❌ {e}\nADB 未连接或设备离线。")
        return
    except Exception as e:
        print(f"初始化 ADBController 失败: {e}")
        return

    if not adb.is_alive():
        print("ADB 未连接或设备离线。")
        return

    resp = Responder(app_config=config, adb=adb)

    # 关闭影响测试的策略
    if hasattr(resp, '_strategy_switches'):
        resp._strategy_switches["silence_skip"] = False
        resp._strategy_switches["jitter_delay"] = False
        resp._strategy_switches["dedup_memory"] = False

    msg = "想买"
    count = 3
    interval = 30
    print(f"设备类型: {'真机' if adb.is_physical_device else '模拟器'}")
    print(f"发送计划: '{msg}' x {count}次，间隔 {interval}秒")

    for i in range(count):
        print(f"\n{'='*50}")
        print(f"[{time.strftime('%X')}] 准备发送第 {i+1}/{count} 次: {msg}")

        success = resp._do_send(msg)

        print(f"[{time.strftime('%X')}] 发送完成，结果: {'✅ 成功' if success else '❌ 失败'}")

        if i < count - 1:
            print(f"休眠 {interval} 秒等待下一次...")
            time.sleep(interval)

    print(f"\n{'='*50}")
    print("v2.1 测试完成。")

if __name__ == "__main__":
    main()
