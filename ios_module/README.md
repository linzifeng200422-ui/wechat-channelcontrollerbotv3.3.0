# iOS 场控模块 v1.0

基于 macOS iPhone 镜像功能（Sequoia 15+）的 iOS 设备控制模块。
通过 Quartz CGEvent 操控镜像窗口，实现截图、点击、输入等能力，与现有 Android ADB 控制器接口对齐。

## 技术方案

- **截图**：`Quartz.CGWindowListCreateImage()` 截取 iPhone 镜像窗口
- **点击/滑动**：`Quartz.CGEvent` 发送鼠标事件
- **文本输入**：AppleScript `keystroke` 或系统剪贴板粘贴
- **OCR**：Apple Vision Framework（本地运行）

## 前置条件

- macOS 15 Sequoia + iPhone iOS 18+
- 同一 Apple ID，双因素认证
- Mac 需 Apple Silicon (M1+) 或 T2 芯片
- 终端 App 授权「辅助功能」+「屏幕录制」权限

## 参考项目

- [iphoneclaw](https://github.com/NoEdgeAI/iphoneclaw) - Python CLI, CGEvent 控制
- [iphone-mirror-mcp](https://github.com/kae-builds/iphone-mirror-mcp) - MCP server, 13 工具
- [mirroir-mcp](https://github.com/nicepkg/mirroir-mcp) - MCP server, 32 工具

## 目录结构

```
ios_module/
├── core/           # 核心控制器（截图、点击、输入）
├── config/         # 配置文件
├── utils/          # 工具函数（日志等）
├── scripts/        # 辅助脚本
├── docs/           # 设计文档
└── .memory/        # 上下文记忆
```
