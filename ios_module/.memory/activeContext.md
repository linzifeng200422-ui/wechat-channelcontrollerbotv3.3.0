# iOS 场控模块 - 当前上下文

## 当前状态
iOS 控制器核心模块开发完成。

## 上次做了什么
- 确认了用户环境为 M4 (macOS 15.4)，完全满足要求
- 安装了原生依赖 `pyobjc-framework-Quartz`, `pyobjc-framework-Vision` 等
- 开发了 `ios_mirror_controller.py` 提供原生的截图、点击、文本输入、动态坐标查找(Vision OCR)能力
- 开发了 `device_factory.py` 提供设备分发抽象层，包装并抹平了 Android/iOS 的接口差异

## 下一步
- 需要用户在真机和 Mac 上运行此脚本，实测连接、截图、点击和 OCR 表现
- 实测通过后将该类正式挂载入现有的机器人 Responder 进程

## 关键技术决策
- 方案：基于 macOS iPhone 镜像 + CGEvent（不需要 WDA/Xcode/开发者账号）
- 参考：iphoneclaw（Python, CGEvent）、iphone-mirror-mcp（TS, CGEvent+OCR）
- 截图：Quartz CGWindowListCreateImage
- 点击：Quartz CGEvent 鼠标事件
- 文本输入：AppleScript keystroke 或剪贴板粘贴
- OCR：Apple Vision Framework
