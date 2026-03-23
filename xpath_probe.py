"""
xpath_probe.py — 视频号直播间 UI 节点探测工具

用法：
  1. 用 MuMu 里的微信进入任意视频号直播间（有弹幕刷的那种）
  2. 运行此脚本：python3 xpath_probe.py
  3. 脚本暂停等你按 Enter，之后打印弹幕区域的控件结构
"""
import logging
from appium import webdriver
from appium.options.android import UiAutomator2Options
from selenium.webdriver.common.by import By

logging.basicConfig(level=logging.WARNING)  # 屏蔽 Appium 详细日志

APPIUM_URL = "http://127.0.0.1:4723"
DEVICE = "127.0.0.1:16384"

options = UiAutomator2Options()
options.platform_name = 'Android'
options.device_name = DEVICE
options.platform_version = '12.0'
options.app_package = 'com.tencent.mm'
options.app_activity = '.ui.LauncherUI'
options.no_reset = True
options.automation_name = 'UiAutomator2'

print("正在连接 MuMu 模拟器...")
try:
  driver = webdriver.Remote(APPIUM_URL, options=options)
except Exception as e:
  print(f"❌ 连接失败: {e}")
  print("请确认：1) Appium server 运行中  2) MuMu 已启动  3) adb connect 127.0.0.1:16384")
  raise SystemExit(1)

print(f"✅ 连接成功，当前界面: {driver.current_activity}")
print("\n👉 请在 MuMu 里手动进入视频号直播间，进去后按 Enter 继续...")
input()

print("\n正在扫描页面 UI 节点...\n")

# 打印所有 TextView
elements = driver.find_elements(By.CLASS_NAME, "android.widget.TextView")
print(f"发现 {len(elements)} 个 TextView:\n")
print(f"{'序号':<5} {'内容预览':<30}{'resource-id'}")
print("-" * 70)
for i, el in enumerate(elements):
  try:
    text = (el.text or "").strip().replace('\n', ' ')[:28]
    res_id = el.get_attribute('resource-id') or ''
    print(f"{i:<5} {text:<30}{res_id}")
  except Exception:
    pass

# 打印弹幕相关容器
print("\n--- 弹幕/滚动容器（RecyclerView / ListView / ScrollView）---")
for cls in ["android.widget.ListView", "androidx.recyclerview.widget.RecyclerView",
            "android.widget.ScrollView", "android.widget.FrameLayout"]:
  found = driver.find_elements(By.CLASS_NAME, cls)
  if found:
    print(f"\n[{cls}] × {len(found)}:")
    for el in found[:3]:
      res_id = el.get_attribute('resource-id') or ''
      bounds = el.get_attribute('bounds') or ''
      print(f"  resource-id={res_id}  bounds={bounds}")

driver.quit()
print("\n✅ 探测完成")
