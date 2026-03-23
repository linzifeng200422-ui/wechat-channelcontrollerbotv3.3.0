# 视频号场控机器人 状态跟踪

## 当前状态
- 项目主干线：v2.2
- 重写了 `auto_detect_device`，从单纯的模拟器端口嗅探升级为 5 步完整诊断流程

## 上次做了什么
1. 用户反馈插了三星手机但程序报错找不到端口
2. 排查发现 macOS USB 层识别到 `SAMSUNG_Android`，但 `adb devices` 为空（手机 USB 调试未授权或未开启）
3. 重写 `core/adb_controller.py` 中 `auto_detect_device`，5 步诊断：
   - 第1步：查 adb 当前已有设备（包括 USB 直连手机）
   - 第2步：嗅探常见模拟器端口（16384/7555/5555/62001/16416）
   - 第3步：自动重启 adb server 后再试
   - 第4步：检查 unauthorized/offline 设备并给出授权引导
   - 第5步：通过 macOS `ioreg` 检测 USB 层 Android 设备，精确诊断手机在但 adb 看不到的原因
4. 新增 `_check_usb_android_devices()` 和 `_get_all_adb_devices_raw()` 方法
5. 过滤了键盘/鼠标等外设误识别

## 下一步具体操作
- 用户需要在三星手机上开启 USB 调试并授权
- 授权后重新运行程序，auto_detect 应该能自动识别

## 关键报错和技术决策
- **根因**: 三星手机 USB 调试未授权（macOS 看到设备但 adb 看不到）
- **修复**: auto_detect_device 现在能精确诊断这种情况并给出 5 条排查建议
