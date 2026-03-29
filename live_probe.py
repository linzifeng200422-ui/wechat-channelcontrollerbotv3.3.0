"""
live_probe.py — 自动进入直播间并扫描弹幕控件结构

自动流程：从发现页点击"直播" → 等待直播间加载 → 扫描所有 UI 节点
"""
import logging
import time
from appium import webdriver
from appium.options.android import UiAutomator2Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

logging.basicConfig(level=logging.WARNING)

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

print("连接 MuMu...")
driver = webdriver.Remote(APPIUM_URL, options=options)
try:
  act = driver.current_activity
  print(f"✅ 连接成功: {act}")

  # 如果不在发现页，先点发现 tab
  if 'LauncherUI' in act:
    try:
      discover_tabs = driver.find_elements(By.XPATH,
        "//android.widget.TextView[@text='发现' and @resource-id='com.tencent.mm:id/icon_tv']")
      if discover_tabs:
        discover_tabs[0].click()
        time.sleep(1)
        print("已点击「发现」tab")
    except Exception:
      pass

  # 点击「直播」
  try:
    live_btn = WebDriverWait(driver, 5).until(
      EC.element_to_be_clickable((By.XPATH, "//android.widget.TextView[@text='直播']"))
    )
    live_btn.click()
    print("已点击「直播」，等待加载...")
    time.sleep(5)  # 等直播列表加载
  except Exception as e:
    print(f"找不到「直播」入口: {e}")
    raise SystemExit(1)

  # 检查当前页面
  act2 = driver.current_activity
  print(f"当前页面: {act2}")

  # 如果进入了直播列表，尝试点第一个直播间
  elements = driver.find_elements(By.CLASS_NAME, "android.widget.TextView")
  print(f"\n=== 直播列表页 ({len(elements)} 个 TextView) ===")
  for i, el in enumerate(elements[:15]):
    try:
      text = (el.text or "").strip().replace('\n', ' ')[:28]
      res_id = el.get_attribute('resource-id') or ''
      print(f"  {i:<4} {text:<30}{res_id}")
    except Exception:
      pass

  # 点击第一个可用的直播间（通常是列表里的第一个非标题元素）
  print("\n尝试进入第一个直播间...")
  try:
    # 微信直播列表通常是 RecyclerView 里的 item
    items = driver.find_elements(By.XPATH,
      "//androidx.recyclerview.widget.RecyclerView//android.widget.FrameLayout")
    if not items:
      items = driver.find_elements(By.XPATH,
        "//android.widget.ListView//android.widget.LinearLayout")
    if items:
      items[0].click()
      print("已点击第一个直播间，等待加载...")
      time.sleep(5)
    else:
      print("未找到直播间列表项，等你手动点一个直播间...")
      time.sleep(10)
  except Exception as e:
    print(f"点击直播间失败: {e}")
    time.sleep(10)

  # === 直播间弹幕扫描 ===
  act3 = driver.current_activity
  print(f"\n=== 当前页面: {act3} ===")
  print("\n--- 所有 TextView ---")
  elements = driver.find_elements(By.CLASS_NAME, "android.widget.TextView")
  print(f"共 {len(elements)} 个:")
  for i, el in enumerate(elements):
    try:
      text = (el.text or '').strip().replace('\n', ' ')[:40]
      res_id = el.get_attribute('resource-id') or ''
      cls = el.get_attribute('class') or ''
      print(f"  {i:<4} {text:<42}{res_id}")
    except Exception:
      pass
  print("\n--- 容器控件 ---")
  for cls in ["android.widget.ListView", "androidx.recyclerview.widget.RecyclerView",
              "android.widget.ScrollView", "android.view.ViewGroup"]:
    found = driver.find_elements(By.CLASS_NAME, cls)
    if found:
      print(f"\n[{cls}] × {len(found)}:")
      for j, el in enumerate(found[:5]):
        res_id = el.get_attribute('resource-id') or ''
        bounds = el.get_attribute('bounds') or ''
        print(f"  #{j} id={res_id}  bounds={bounds}")
  # 专门查找 EditText（输入框）
  print("\n--- EditText（输入框）---")
  inputs = driver.find_elements(By.CLASS_NAME, "android.widget.EditText")
  for i, el in enumerate(inputs):
    res_id = el.get_attribute('resource-id') or ''
    text = (el.text or '').strip()[:30]
    print(f"  #{i} id={res_id} text={text}")
  # 查找按钮
  print("\n--- Button ---")
  buttons = driver.find_elements(By.CLASS_NAME, "android.widget.Button")
  for i, el in enumerate(buttons):
    res_id = el.get_attribute('resource-id') or ''
    text = (el.text or '').strip()[:30]
    print(f"  #{i} id={res_id} text={text}")
finally:
  driver.quit()
print("\n✅ 探测完成")
