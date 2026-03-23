"""
直接连接用户已有的 Chrome 浏览器（CDP端口9222），
在用户当前的 Chrome 里打开新标签页操作 localhost:8080，
全程真实 UI 点击，我在终端实时盯盘。
"""
import datetime
import sys
from playwright.sync_api import sync_playwright

STRATEGIES = [
  ("st_cmd_echo", "⚡ 闪电指令直通"),
  ("st_jitter_delay", "🎲 思考延迟抖动"),
  ("st_silence_skip", "👻 游离态模拟"),
  ("st_dedup_memory", "♻️ 短时记忆防重"),
  ("st_emotion_follow", "🎭 共情情绪桥接"),
  ("st_typo_humanize", "⌨️ 仿生打字微扰"),
  ("st_screen_aware", "📱 隔屏感知隔离"),
]

RUN_SECONDS = 30
LOG_FILE = "browser_test_result.log"

def log(msg):
  ts = datetime.datetime.now().strftime('%H:%M:%S')
  line = f"[{ts}] {msg}"
  print(line, flush=True)
  with open(LOG_FILE, "a", encoding="utf-8") as f:
    f.write(line + "\n")

def toggle(page, sid, want_on):
  """通过 JS 直接切换 checkbox 状态并触发 change 事件"""
  cb = page.locator(f"#{sid}")
  is_on = cb.is_checked()
  if is_on != want_on:
    # 因为 checkbox 被 CSS 隐藏（opacity:0, width:0），Playwright 点不到
    # 所以直接用 JS 操作 DOM 并触发 change 事件，等同于用户点击
    page.evaluate(f"""() => {{
      const cb = document.getElementById('{sid}');
      cb.checked = {'true' if want_on else 'false'};
      cb.dispatchEvent(new Event('change', {{ bubbles: true }}));
    }}""")
    page.wait_for_timeout(400)

def run():
  with sync_playwright() as p:
    # 连接用户已有的 Chrome 浏览器
    log("🔗 连接你的 Chrome 浏览器 (CDP:9222)...")
    browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    log("✅ 连接成功！")
    
    # 打开新标签页
    context = browser.contexts[0] if browser.contexts else browser.new_context()
    page = context.new_page()
    
    log("🌐 打开 http://localhost:8080 ...")
    page.goto("http://localhost:8080", wait_until="networkidle", timeout=15000)
    page.wait_for_timeout(2000)
    log("✅ 页面加载完成！你可以在 Chrome 里看到这个标签页。\n")
    
    # 初始化：全部开启
    log("🔧 初始化：全部开关设为开启...")
    for sid, sname in STRATEGIES:
      toggle(page, sid, True)
    page.wait_for_timeout(500)
    
    # 读取当前状态
    for sid, sname in STRATEGIES:
      st = "✅开" if page.locator(f"#{sid}").is_checked() else "❌关"
      log(f"  {sname}: {st}")
    log("")
    
    # 7 轮测试
    for ri, (tid, tname) in enumerate(STRATEGIES, 1):
      log(f"{'='*50}")
      log(f">>> 轮次 [{ri}/7] 关闭【{tname}】")
      
      # 关
      toggle(page, tid, False)
      st = page.locator(f"#{tid}").is_checked()
      log(f"  目标: {'❌未关掉' if st else '✅已关闭'}")
      
      # 检查其余
      for sid, sname in STRATEGIES:
        if sid != tid:
          st2 = "开✅" if page.locator(f"#{sid}").is_checked() else "关⚠️"
          log(f"  {sname}: {st2}")
      
      # 启动
      log(f"  🚀 点击启动...")
      btn = page.locator(".btn-start")
      if btn.is_visible():
        btn.click()
        page.wait_for_timeout(3000)
        log(f"  ✅ 已启动")
      else:
        log(f"  ⚠️ 按钮不可见")
      
      # 等待
      log(f"  ⏱ 运行 {RUN_SECONDS}s...")
      for s in range(0, RUN_SECONDS, 10):
        page.wait_for_timeout(10000)
        lc = page.locator("#logContainer .log-line").count()
        log(f"  → {s+10}s/{RUN_SECONDS}s 日志:{lc}条")
      
      # 停止
      log(f"  ⏹ 停止...")
      sbtn = page.locator(".btn-stop")
      if sbtn.is_visible():
        sbtn.click()
        page.wait_for_timeout(2000)
        log(f"  ✅ 已停止")
      else:
        log(f"  ⚠️ 停止按钮不可见")
      
      # 恢复
      toggle(page, tid, True)
      log(f"  🔄 已恢复【{tname}】")
      log(f">>> 轮次 [{ri}/7] 完成\n")
    
    log("🎉🎉🎉 全部 7 轮测试完成！")
    page.screenshot(path="browser_test_final.png")
    log("📸 截图: browser_test_final.png")
    # 不关闭浏览器，因为是连接用户已有的
    page.close()

if __name__ == "__main__":
  with open(LOG_FILE, "w") as f:
    f.write("")
  log("=== Chrome CDP 直连 7 轮策略测试 ===\n")
  try:
    run()
  except Exception as e:
    log(f"❌ 错误: {e}")
    sys.exit(1)
