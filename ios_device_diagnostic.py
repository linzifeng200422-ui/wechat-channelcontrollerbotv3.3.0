#!/opt/homebrew/bin/python3
"""
ios_device_diagnostic.py — iOS设备连接诊断工具

帮助诊断iOS设备连接问题，包括：
1. WDA (WebDriverAgent) 状态检查
2. USB连接状态
3. 音频设备检测
4. 网络连接测试
5. 完整配置指导
"""

import sys
import os
import subprocess
import socket
import time
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from core.apple_device_controller import scan_wda_on_wifi, check_iphone_audio_device

def run_command(cmd, description=""):
    """运行命令并返回结果"""
    try:
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=10)
        return result.returncode == 0, result.stdout.strip(), result.stderr.strip()
    except Exception as e:
        return False, "", str(e)

def check_usb_connection():
    """检查USB连接状态"""
    print("🔌 检查USB连接状态...")
    print("-" * 50)

    # 检查系统报告
    success, stdout, stderr = run_command("system_profiler SPUSBDataType | grep -A 10 -B 2 iPhone")
    if success and stdout:
        print("✅ 检测到iPhone USB连接:")
        print(stdout)
        return True
    else:
        print("❌ 未检测到iPhone USB连接")
        print("💡 请检查：")
        print("   1. iPhone是否通过USB线连接到Mac")
        print("   2. 尝试拔插USB线")
        print("   3. 确认iPhone屏幕上显示'信任此计算机'并点击信任")
        return False

def check_wda_status():
    """检查WDA状态"""
    print("\n📱 检查WebDriverAgent (WDA) 状态...")
    print("-" * 50)

    # 扫描WDA设备
    print("🔍 扫描局域网WDA设备...")
    found_ips = scan_wda_on_wifi(timeout=5.0)

    if found_ips:
        print(f"✅ 发现 {len(found_ips)} 个WDA设备:")
        for ip in found_ips:
            print(f"   📍 {ip}:{8100}")
        return True, found_ips[0]
    else:
        print("❌ 未发现WDA设备")
        print("💡 WDA安装和配置步骤：")
        print("   1. 安装Xcode (App Store下载)")
        print("   2. 克隆WebDriverAgent:")
        print("      git clone https://github.com/appium/WebDriverAgent.git")
        print("   3. 进入WebDriverAgent目录，安装依赖:")
        print("      cd WebDriverAgent")
        print("      ./Scripts/bootstrap.sh")
        print("   4. 打开WebDriverAgent.xcodeproj")
        print("   5. 选择WebDriverAgentRunner target")
        print("   6. 选择你的iPhone作为运行目标")
        print("   7. 点击运行 (▶️)")
        print("   8. 等待Xcode编译并安装到iPhone")
        print("   9. iPhone上会显示'信任开发者证书'，点击信任")
        print("   10. WDA将在iPhone上启动，显示IP地址")
        return False, None

def check_audio_device():
    """检查音频设备"""
    print("\n🎧 检查iPhone音频设备...")
    print("-" * 50)

    audio_device = check_iphone_audio_device()
    if audio_device:
        print(f"✅ 检测到iPhone音频设备: {audio_device}")
        return True
    else:
        print("❌ 未检测到iPhone音频设备")
        print("💡 配置步骤：")
        print("   1. 打开'应用程序' > '实用工具' > '音频MIDI设置'")
        print("   2. 连接iPhone后，找到iPhone音频设备")
        print("   3. 确保iPhone音频设备已启用")
        print("   4. 在'输入'选项卡中选择iPhone作为输入设备")
        print("   5. 调整输入音量")
        return False

def check_network_connectivity():
    """检查网络连接"""
    print("\n🌐 检查网络连接...")
    print("-" * 50)

    # 获取本地IP
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
        print(f"📍 本机IP: {local_ip}")
    except Exception as e:
        print(f"❌ 无法获取本地IP: {e}")
        return False

    # 检查端口8100是否被占用
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        result = s.connect_ex((local_ip, 8100))
        s.close()
        if result == 0:
            print("⚠️ 本机8100端口已被占用，可能影响WDA连接")
        else:
            print("✅ 本机8100端口可用")
    except Exception as e:
        print(f"❌ 检查端口失败: {e}")

    return True

def check_dependencies():
    """检查依赖项"""
    print("\n📦 检查Python依赖...")
    print("-" * 50)

    required_packages = [
        ("wda", "wda"),      # WebDriverAgent客户端
        ("pyaudio", "pyaudio"),  # 音频处理
        ("pillow", "PIL"),    # 图像处理 (pip名→import名)
        ("requests", "requests"), # HTTP请求
    ]

    missing = []
    for pip_name, import_name in required_packages:
        try:
            __import__(import_name)
            print(f"✅ {pip_name}")
        except ImportError:
            print(f"❌ {pip_name} (缺失)")
            missing.append(pip_name)

    if missing:
        print(f"\n💡 安装缺失的依赖: pip install {' '.join(missing)}")

    return len(missing) == 0

def test_wda_connection(wda_ip):
    """测试WDA连接"""
    print(f"\n🔗 测试WDA连接 ({wda_ip})...")
    print("-" * 50)

    try:
        import requests

        # 直接使用requests测试WDA连接
        wda_url = f"http://{wda_ip}:8100/status"
        response = requests.get(wda_url, timeout=5)

        if response.status_code == 200:
            status_data = response.json()
            print("✅ WDA连接成功")
            print(f"   📱 设备就绪: {status_data.get('ready', 'Unknown')}")
            print(f"   🔗 会话ID: {status_data.get('sessionId', 'None')}")
            return True
        else:
            print(f"❌ WDA响应异常: HTTP {response.status_code}")
            return False

    except requests.exceptions.RequestException as e:
        print(f"❌ WDA连接异常: {e}")
        return False
    except Exception as e:
        print(f"❌ WDA测试失败: {e}")
        return False

def generate_config_file(wda_ip):
    """生成配置文件"""
    print("\n📝 生成配置文件...")
    print("-" * 50)

    config_content = f'''# iOS设备配置
DEVICE_TYPE=ios
IOS_WIFI_IP={wda_ip}

# MiniMax API配置 (需要设置你的API Key)
MINIMAX_API_KEY=your_minimax_api_key_here

# ASR配置 (可选)
ASR_ENGINE=openai_whisper
'''

    config_path = project_root / ".env"
    try:
        with open(config_path, 'w', encoding='utf-8') as f:
            f.write(config_content)
        print(f"✅ 配置文件已生成: {config_path}")
        print("💡 请编辑此文件，填入你的MiniMax API Key")
    except Exception as e:
        print(f"❌ 生成配置文件失败: {e}")

def main():
    """主函数"""
    print("🔧 iOS设备连接诊断工具")
    print("=" * 60)
    print("此工具将帮助你诊断iOS设备连接问题")
    print("请按照提示逐步检查和配置")
    print("=" * 60)

    results = {}

    # 1. 检查依赖
    results['dependencies'] = check_dependencies()

    # 2. 检查USB连接
    results['usb'] = check_usb_connection()

    # 3. 检查WDA状态
    wda_success, wda_ip = check_wda_status()
    results['wda'] = wda_success

    # 4. 检查音频设备
    results['audio'] = check_audio_device()

    # 5. 检查网络连接
    results['network'] = check_network_connectivity()

    # 6. 测试WDA连接
    if wda_success and wda_ip:
        results['wda_connection'] = test_wda_connection(wda_ip)
    else:
        results['wda_connection'] = False

    # 输出总结
    print("\n" + "=" * 60)
    print("📊 诊断结果总结")
    print("=" * 60)

    checks = [
        ("Python依赖", results['dependencies']),
        ("USB连接", results['usb']),
        ("WDA状态", results['wda']),
        ("音频设备", results['audio']),
        ("网络连接", results['network']),
        ("WDA连接", results['wda_connection']),
    ]

    all_passed = True
    for name, status in checks:
        icon = "✅" if status else "❌"
        print(f"{icon} {name}")
        if not status:
            all_passed = False

    print("-" * 60)
    if all_passed:
        print("🎉 所有检查通过！iOS设备已准备就绪")
        if wda_ip:
            generate_config_file(wda_ip)
        print("\n🚀 现在可以运行主程序了！")
    else:
        print("⚠️ 部分检查失败，请根据上述提示修复问题")
        print("\n🔄 修复完成后，重新运行此诊断工具")

    return 0 if all_passed else 1

if __name__ == "__main__":
    sys.exit(main())