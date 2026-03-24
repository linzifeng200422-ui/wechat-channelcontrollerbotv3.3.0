# iOS 场控模块 - 当前上下文

## 当前状态
项目初始化完成，脚手架已搭建。

## 上次做了什么
- 创建了 `ios_module/` 目录结构
- 完成了 README.md 和 requirements.txt
- 调研了 5 个基于 macOS iPhone 镜像的开源方案
- 确定采用 iphoneclaw 的 CGEvent 技术路线

## 下一步
- 确认用户 Mac/iPhone 环境（芯片、macOS 版本、iOS 版本）
- 设计 `ios_mirror_controller.py` 核心控制器接口
- 与现有 `adb_controller.py` 接口对齐

## 关键技术决策
- 方案：基于 macOS iPhone 镜像 + CGEvent（不需要 WDA/Xcode/开发者账号）
- 参考：iphoneclaw（Python, CGEvent）、iphone-mirror-mcp（TS, CGEvent+OCR）
- 截图：Quartz CGWindowListCreateImage
- 点击：Quartz CGEvent 鼠标事件
- 文本输入：AppleScript keystroke 或剪贴板粘贴
- OCR：Apple Vision Framework
