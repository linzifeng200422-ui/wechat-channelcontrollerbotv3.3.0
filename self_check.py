"""
self_check.py — 环境自检诊断工具 v1.0

客户遇到问题时，先运行这个脚本，把输出发过来就能精确定位问题。
可独立运行，也被 安装并启动.bat / start.bat 在启动前自动调用。

用法：python self_check.py
"""
import sys
import os
import platform
import subprocess
import shutil
from pathlib import Path

# 颜色输出（Windows CMD 支持 ANSI 需要初始化）
if platform.system() == "Windows":
  os.system("")  # 启用 Windows CMD 的 ANSI 转义序列

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
RESET = "\033[0m"
BOLD = "\033[1m"

PASS = f"{GREEN}✅ PASS{RESET}"
FAIL = f"{RED}❌ FAIL{RESET}"
WARN = f"{YELLOW}⚠️  WARN{RESET}"

PROJECT_ROOT = Path(__file__).resolve().parent
results = []  # 收集所有检查结果


def check(name, ok, detail="", fix=""):
  """记录一项检查结果"""
  status = PASS if ok else FAIL
  results.append({"name": name, "ok": ok, "detail": detail, "fix": fix})
  print(f"  {status}  {name}")
  if detail:
    print(f"         {detail}")
  if not ok and fix:
    print(f"         {YELLOW}修复: {fix}{RESET}")
  return ok


def warn(name, detail="", fix=""):
  """记录一项警告"""
  results.append({"name": name, "ok": True, "detail": detail, "fix": fix, "warn": True})
  print(f"  {WARN}  {name}")
  if detail:
    print(f"         {detail}")
  if fix:
    print(f"         {YELLOW}建议: {fix}{RESET}")


def section(title):
  """打印分区标题"""
  print(f"\n{CYAN}{BOLD}{'='*50}")
  print(f"  {title}")
  print(f"{'='*50}{RESET}")


def run_all_checks():
  """运行全部自检"""
  print(f"\n{BOLD}视频号场控机器人 v3.0.0 — 环境自检诊断{RESET}")
  print(f"运行时间: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
  print(f"操作系统: {platform.system()} {platform.release()} ({platform.machine()})")
  print(f"项目目录: {PROJECT_ROOT}")

  # ============ 1. Python 环境 ============
  section("1. Python 环境")

  py_ver = sys.version_info
  check(
    "Python 版本",
    py_ver >= (3, 10),
    f"当前: {sys.version.split()[0]}",
    "请安装 Python 3.10+: https://www.python.org/downloads/"
  )

  # 检查 venv
  if platform.system() == "Windows":
    venv_python = PROJECT_ROOT / "venv" / "Scripts" / "python.exe"
    venv_pip = PROJECT_ROOT / "venv" / "Scripts" / "pip.exe"
  else:
    venv_python = PROJECT_ROOT / "venv" / "bin" / "python3"
    venv_pip = PROJECT_ROOT / "venv" / "bin" / "pip"

  check(
    "虚拟环境 (venv)",
    venv_python.exists(),
    f"路径: {venv_python}",
    "运行 安装并启动.bat 会自动创建"
  )

  # ============ 2. Python 依赖 ============
  section("2. Python 依赖包")

  # 核心依赖列表：(import名, pip包名, 是否必须)
  deps = [
    ("easyocr", "easyocr", True),
    ("flask", "flask", True),
    ("flask_socketio", "flask-socketio", True),
    ("openai", "openai", True),
    ("dotenv", "python-dotenv", True),
    ("PIL", "Pillow", True),
    ("requests", "requests", True),
    ("cryptography", "cryptography", True),
    ("dashscope", "dashscope", True),
    ("numpy", "numpy", True),
    ("torch", "torch", True),
    ("sounddevice", "sounddevice", False),
    ("soundcard", "soundcard", False),
  ]

  for import_name, pip_name, required in deps:
    try:
      __import__(import_name)
      check(f"{pip_name}", True)
    except ImportError:
      if required:
        check(f"{pip_name}", False, "未安装", f"pip install {pip_name}")
      else:
        warn(f"{pip_name} (可选)", "未安装，不影响核心功能", f"pip install {pip_name}")

  # ============ 3. ADB 连接 ============
  section("3. ADB 连接")

  # 检查 ADB 可执行文件
  adb_bundled = PROJECT_ROOT / "platform-tools" / ("adb.exe" if platform.system() == "Windows" else "adb")
  adb_path = None

  if adb_bundled.exists():
    adb_path = str(adb_bundled)
    check("ADB 可执行文件", True, f"内置: {adb_bundled}")
  elif shutil.which("adb"):
    adb_path = shutil.which("adb")
    check("ADB 可执行文件", True, f"系统: {adb_path}")
  else:
    check("ADB 可执行文件", False, fix="请确保 platform-tools/ 目录存在")

  # 检查 ADB 连接
  if adb_path:
    try:
      # 设置 PATH 包含内置 platform-tools
      env = os.environ.copy()
      if adb_bundled.exists():
        env["PATH"] = str(adb_bundled.parent) + os.pathsep + env.get("PATH", "")

      result = subprocess.run(
        [adb_path, "devices"],
        capture_output=True, text=True, timeout=5, env=env
      )
      lines = result.stdout.strip().split('\n')
      devices = []
      for line in lines[1:]:
        parts = line.strip().split()
        if len(parts) >= 2:
          devices.append((parts[0], parts[1]))

      online = [d for d in devices if d[1] == "device"]
      offline = [d for d in devices if d[1] != "device"]

      if online:
        check("ADB 设备连接", True, f"在线设备: {', '.join(d[0] for d in online)}")
      else:
        detail = "无在线设备"
        if offline:
          detail += f" (离线/未授权: {', '.join(f'{d[0]}[{d[1]}]' for d in offline)})"
        check(
          "ADB 设备连接", False, detail,
          "请先启动 MuMu 模拟器，或执行: adb connect 127.0.0.1:16384"
        )
    except subprocess.TimeoutExpired:
      check("ADB 设备连接", False, "adb devices 超时", "adb kill-server && adb start-server")
    except Exception as e:
      check("ADB 设备连接", False, f"异常: {e}")

  # ============ 4. 配置文件 ============
  section("4. 配置文件")

  env_file = PROJECT_ROOT / ".env"
  env_example = PROJECT_ROOT / ".env.example"
  env_enc = PROJECT_ROOT / ".env.enc"

  if env_enc.exists():
    check(".env.enc (加密配置)", True)
    # 尝试解密
    try:
      sys.path.insert(0, str(PROJECT_ROOT))
      from config.crypto import decrypt_env
      cfg = decrypt_env(env_enc)
      check("加密配置解密", True, f"成功读取 {len(cfg)} 项配置")
    except PermissionError:
      check("加密配置解密", False, "机器指纹不匹配", "当前机器与加密时不同，需重新生成 .env.enc")
    except Exception as e:
      check("加密配置解密", False, str(e))
  elif env_file.exists():
    check(".env (明文配置)", True)
    # 检查关键配置项
    env_content = env_file.read_text(encoding="utf-8", errors="replace")
    has_nickname = False
    nickname_value = ""
    for line in env_content.splitlines():
      line = line.strip()
      if line.startswith("BOT_NICKNAME="):
        nickname_value = line.split("=", 1)[1].strip().strip("'\"")
        has_nickname = bool(nickname_value) and nickname_value != "你的微信昵称"
        break

    if has_nickname:
      check("BOT_NICKNAME (微信昵称)", True, f"值: {nickname_value}")
    else:
      warn(
        "BOT_NICKNAME 未设置",
        f"当前值: '{nickname_value}'",
        "编辑 .env 文件，将 BOT_NICKNAME 改为你的微信昵称（防止自回复死循环）"
      )
  else:
    check(".env 配置文件", False, "不存在", "运行 安装并启动.bat 会自动从 .env.example 创建")

  # 检查硬编码 API Key
  try:
    sys.path.insert(0, str(PROJECT_ROOT))
    from config.settings import _HARDCODED_LLM_API_KEY, _HARDCODED_ASR_API_KEY
    has_llm_key = bool(_HARDCODED_LLM_API_KEY)
    has_asr_key = bool(_HARDCODED_ASR_API_KEY)
    check("LLM API Key (内置)", has_llm_key, f"前6位: {_HARDCODED_LLM_API_KEY[:6]}..." if has_llm_key else "空")
    check("ASR API Key (内置)", has_asr_key, f"前6位: {_HARDCODED_ASR_API_KEY[:6]}..." if has_asr_key else "空")
  except Exception as e:
    check("API Key 检查", False, f"import 失败: {e}")

  # ============ 5. APK 文件 ============
  section("5. APK 文件")

  apk_dir = PROJECT_ROOT / "apk"
  apk_files = [
    ("uia2-server.apk", "UIA2 Server"),
    ("uia2-server-test.apk", "UIA2 Server Test"),
    ("appium-settings.apk", "Appium Settings"),
  ]
  for filename, desc in apk_files:
    path = apk_dir / filename
    if path.exists():
      size_mb = path.stat().st_size / 1024 / 1024
      check(f"{desc}", True, f"{filename} ({size_mb:.1f}MB)")
    else:
      check(f"{desc}", False, f"{filename} 缺失", "请从安装包重新解压")

  # ============ 6. 网络连接 ============
  section("6. 网络连接")

  # 测试关键服务可达性
  import urllib.request
  test_urls = [
    ("DashScope API (LLM/ASR)", "https://dashscope.aliyuncs.com"),
    ("PyPI (pip 下载)", "https://pypi.org/simple/"),
    ("PyTorch wheels", "https://download.pytorch.org/whl/cpu/"),
  ]
  for name, url in test_urls:
    try:
      req = urllib.request.Request(url, method="GET")
      resp = urllib.request.urlopen(req, timeout=5)
      check(name, True, f"HTTP {resp.status}")
    except urllib.error.HTTPError as e:
      # 4xx/5xx 但能连通说明网络正常
      check(name, True, f"可达 (HTTP {e.code})")
    except Exception as e:
      err_msg = str(e)[:60]
      check(name, False, err_msg, "检查网络连接或防火墙设置")

  # ============ 7. 端口检查 ============
  section("7. 端口占用")

  import socket
  ports = [
    (8080, "Web UI"),
    (16790, "UIA2 转发"),
  ]
  for port, desc in ports:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(1)
    result = sock.connect_ex(("127.0.0.1", port))
    sock.close()
    if result == 0:
      warn(f"端口 {port} ({desc})", "已被占用", f"可能有其他程序正在使用，或机器人已在运行")
    else:
      check(f"端口 {port} ({desc})", True, "空闲可用")

  # ============ 汇总 ============
  section("诊断汇总")

  total = len(results)
  passed = sum(1 for r in results if r["ok"])
  failed = [r for r in results if not r["ok"]]
  warnings = [r for r in results if r.get("warn")]

  print(f"\n  总计: {total} 项检查")
  print(f"  通过: {GREEN}{passed}{RESET}")
  if failed:
    print(f"  失败: {RED}{len(failed)}{RESET}")
    print(f"\n  {RED}{BOLD}需要修复的问题:{RESET}")
    for i, r in enumerate(failed, 1):
      print(f"    {i}. {r['name']}: {r['detail']}")
      if r.get("fix"):
        print(f"       → {r['fix']}")
  if warnings:
    print(f"  警告: {YELLOW}{len(warnings)}{RESET}")

  if not failed:
    print(f"\n  {GREEN}{BOLD}🎉 所有检查通过！系统可以正常启动。{RESET}")
  else:
    print(f"\n  {RED}{BOLD}⛔ 存在 {len(failed)} 个问题需要修复后才能正常运行。{RESET}")
    print(f"  {YELLOW}请将以上完整输出截图发给技术支持。{RESET}")

  print()
  return len(failed) == 0


if __name__ == "__main__":
  ok = run_all_checks()
  if platform.system() == "Windows":
    input("按回车键退出...")
  sys.exit(0 if ok else 1)
