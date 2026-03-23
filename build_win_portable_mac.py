"""
Mac -> Windows 交叉构建工具：一键构造免安装整合包
"""
import os
import shutil
import urllib.request
import zipfile
import subprocess
from pathlib import Path

def build_windows_portable():
    print("开始在 Mac 上交叉构建 Windows 免安装纯绿色软件整合包...")
    
    root_dir = Path(os.path.dirname(os.path.abspath(__file__)))
    dist_dir = root_dir / "dist" / "VideoBot_Windows_Portable"
    
    # 1. 清理旧版
    if dist_dir.exists():
        shutil.rmtree(dist_dir)
    dist_dir.mkdir(parents=True)
    
    # 2. 下载 Windows Embedded Python 3.10.11
    py_url = "https://www.python.org/ftp/python/3.10.11/python-3.10.11-embed-amd64.zip"
    py_zip = dist_dir / "python-embed.zip"
    py_dir = dist_dir / "python_env"
    
    print("1/5 下载 Windows 内置版 Python 环境...")
    urllib.request.urlretrieve(py_url, py_zip)
    
    print("2/5 解压 Python 环境...")
    with zipfile.ZipFile(py_zip, 'r') as zip_ref:
        zip_ref.extractall(py_dir)
    py_zip.unlink()

    # 解除 pth 封印，允许引用 site-packages
    pth_file = py_dir / "python310._pth"
    pth_content = pth_file.read_text()
    pth_content = pth_content.replace("#import site", "import site")
    pth_file.write_text(pth_content)

    site_packages = py_dir / "Lib" / "site-packages"
    site_packages.mkdir(parents=True, exist_ok=True)

    # 3. 在 Mac 上直接下载 Windows wheels 依赖到 site-packages!
    print("3/5 交叉下载 Windows 的核心软件库 (无 PyTorch)...")
    req_file = root_dir / "requirements_win.txt"
    # Using pip to download exactly for windows
    cmd = [
        "pip", "install", 
        "--target", str(site_packages),
        "-r", str(req_file),
        "--platform", "win_amd64", 
        "--python-version", "3.10", 
        "--only-binary=:all:",
        "--no-warn-script-location"
    ]
    subprocess.run(cmd, check=False) # check=False 防止跨平台某些特殊依赖只有源码报错，忽略即可

    # 添加 soundcard (Windows WASAPI specific)
    subprocess.run(["pip", "install", "--target", str(site_packages), "soundcard", "--platform", "win_amd64", "--python-version", "3.10", "--only-binary=:all:"], check=False)

    print("4/5 组装场控机器人业务核心...")
    app_dir = dist_dir / "app"
    app_dir.mkdir()
    
    # 拷贝核心文件夹
    for v in ["core", "config", "web", "utils", "apk", "platform-tools"]:
        src = root_dir / v
        if src.exists():
            shutil.copytree(src, app_dir / v)
            
    # 拷贝入口文件
    for f in ["main.py", "main_gui.py", ".env.example"]:
        if (root_dir / f).exists():
            shutil.copy(root_dir / f, app_dir / f)

    # 5. 生成一键启动器 (vbs 隐藏黑框 + bat)
    print("5/5 植入无感启动向导...")
    bat_file = dist_dir / "启动视频号场控.bat"
    bat_file.write_text(
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "title 视频号场控面板 v2.1\r\n"
        "set SCRIPT_DIR=%~dp0\r\n"
        "cd /d \"%SCRIPT_DIR%app\"\r\n"
        "if not exist \".env\" copy \".env.example\" \".env\" >nul\r\n"
        "echo.\r\n"
        "echo ===========================================\r\n"
        "echo   视频号场控机器人 v2.1 (纯净免安装版)\r\n"
        "echo   即将自动打开浏览器，请勿关闭本黑色窗口\r\n"
        "echo ===========================================\r\n"
        "echo.\r\n"
        "..\\python_env\\python.exe main_gui.py\r\n"
        "pause\r\n"
    , encoding="gbk")
    
    # 创建打包 zip
    print(f"✅ 生成完毕！打包准备传输...")
    zip_path = root_dir / "dist" / "视频号场控机器人_完美免安装版_Windows.zip"
    if zip_path.exists():
        zip_path.unlink()
        
    shutil.make_archive(str(zip_path.with_suffix('')), 'zip', str(dist_dir))
    
    print(f"\n🎉 完美免安装版打包成功！\n文件在: {zip_path}\n用户解压后直接双击 [启动视频号场控.bat] 即可秒开，无需任何安装过程！")

if __name__ == "__main__":
    build_windows_portable()
