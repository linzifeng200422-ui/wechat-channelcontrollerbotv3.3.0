import sys
from config.settings import AppConfig
from core.adb_controller import ADBController

app_config = AppConfig.from_env()
print("目前 .env 中配置的设备:", app_config.ADB_DEVICE)

print("\n--- 裸测 auto_detect_device() ---")
print("检测到的最佳设备:", ADBController.auto_detect_device(preferred_device=app_config.ADB_DEVICE))

print("\n--- 实例化 ADBController() ---")
try:
    adb = ADBController(config=app_config)
    print("最终确定的 adb.device:", adb.device)
except Exception as e:
    print("抛出异常:", e)
