# 🤖 视频号直播间场控机器人 v2.0

> 全自动直播间弹幕识别 + AI 智能回复，让你的直播间永远不冷场！

## ✨ 功能特色

- 🔍 **OCR 弹幕识别** — 通过截图 + OCR 抓取直播间弹幕，不依赖微信接口
- 🧠 **AI 智能回复** — 接入大语言模型（通义千问/DeepSeek/GPT 等），像真人粉丝一样互动
- 🎯 **锚定式场控策略** — 针对犹豫型、需求型、凑热闹型弹幕自动匹配最佳回复
- 🖥️ **Web 控制面板** — 可视化配置、实时弹幕监控、一键启停
- 📸 **截图框选校准** — 在 Web 面板上直接框选弹幕区域，自动计算坐标
- 🔄 **断线自动重连** — 指数退避重试，7×24 小时稳定运行
- 🛡️ **防自回复** — 自动过滤 bot 自己发出的弹幕，杜绝死循环

## 📋 环境要求

| 软件 | 版本 | 说明 |
|------|------|------|
| macOS | 任意 | Windows 理论可用但未测试 |
| Python | 3.10+ | 推荐 3.12 |
| MuMu 模拟器 | 4.x | [下载](https://mumu.163.com/) |
| ADB | 最新 | 安装脚本会自动安装 |

## 🚀 快速开始（3 步）

### 第 1 步：安装

**macOS / Linux：**
```bash
chmod +x setup.sh
./setup.sh
```

**Windows：**
```
双击 setup.bat
```

安装脚本会自动：
- ✅ 检查 Python 和 ADB
- ✅ 创建虚拟环境并安装依赖
- ✅ 生成 `.env` 配置文件

### 第 2 步：配置

编辑 `.env` 文件，**必须填写**：

```bash
nano .env  # 或用任意文本编辑器
```

| 变量 | 说明 | 示例 |
|------|------|------|
| `LLM_API_KEY` | OpenClaw Token | `5660253643d561fbe375850cf9a66aa748aa...` |
| `BOT_NICKNAME` | **你的微信昵称** | `小明` |

> ⚠️ `BOT_NICKNAME` 必须准确填写，否则机器人会回复自己的弹幕导致死循环！

**可选配置：**

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `LLM_API_BASE` | OpenClaw 网关地址 | `http://127.0.0.1:18789/v1` |
| `LLM_MODEL` | 模型名称（OpenClaw 格式） | `bailian/qwen3.5-plus` |
| `REPLY_COOLDOWN` | 回复冷却(秒) | `5` |
| `BOT_PERSONA` | AI 人设提示词 | 热心粉丝 |

**OpenClaw 模型名称示例：**
```
bailian/qwen3.5-plus          # 阿里云百炼 通义千问 3.5
openai/gpt-4                  # OpenAI GPT-4
deepseek/deepseek-chat        # DeepSeek
anthropic/claude-3-sonnet     # Anthropic Claude
```

### 第 3 步：启动

```bash
# 1. 打开 MuMu 模拟器，登录微信，进入一个直播间

# macOS / Linux：
./start.sh

# Windows：双击 start.bat
```

浏览器会自动打开 Web 控制面板 → 点击「📸 截图预览」确认画面 → 点击 **▶ 启动**。

## 🖥️ 控制面板说明

启动后浏览器会自动打开 `http://localhost:8080`：

| 区域 | 功能 |
|------|------|
| 左侧 - 设备连接 | ADB 设备地址配置、截图预览 |
| 左侧 - LLM 配置 | AI 模型参数设置 |
| 左侧 - 场控设置 | 微信昵称、冷却时间、按钮坐标 |
| 右上 - 截图区 | 直播间截图预览，可**拖拽框选弹幕区域** |
| 右下 - 弹幕流 | 实时弹幕捕获和 AI 回复日志 |
| 底部 - 统计 | 弹幕数、回复数、运行时长 |

## 📐 坐标校准

v2.0 新增 **OCR 自动定位**「聊一聊」和「发送」按钮，大多数情况下无需手动配置坐标。

OCR 定位失败时会自动降级到 `.env` 配置的固定坐标。弹幕区域仍需校准：

1. 在 MuMu 中打开直播间
2. 在 Web 面板点击「📸 截图预览」
3. 在截图上**拖拽框选弹幕区域**，坐标自动填入
4. 点击「💾 保存配置」

> 💡 推荐 MuMu 分辨率设置为 **手机模式 1440x2560**，默认坐标即可使用。

## 📁 项目结构

```
├── setup.sh / setup.bat # 一键安装（macOS / Windows）
├── start.sh / start.bat # 一键启动（macOS / Windows）
├── main.py              # 命令行入口
├── main_gui.py          # Web GUI 入口
├── config/
│   └── settings.py      # 配置读取
├── core/
│   ├── adb_controller.py # ADB 截图/点击/剪贴板输入
│   ├── listener.py       # EasyOCR 弹幕识别
│   └── responder.py      # LLM 回复 + 弹幕发送
├── web/
│   ├── app.py            # Flask 后端
│   └── templates/
│       └── index.html    # 控制面板前端
├── utils/
│   └── logger.py         # 日志
├── apk/                  # UIA2 APK（首次自动安装到模拟器）
├── .env.example          # 配置模板
└── requirements.txt      # Python 依赖
```

## ❓ 常见问题

**Q: ADB 连接不上？**
> 打开 MuMu 设置 → 连接 → ADB 调试，查看端口号，填入 `.env` 的 `ADB_DEVICE`。

**Q: OCR 识别不到弹幕？**
> 用 Web 面板截图检查弹幕区域是否正确覆盖了弹幕文字。尝试调大区域范围。

**Q: 中文发送乱码？**
> 机器人首次运行会自动安装 UIA2 组件到模拟器。如果仍有问题，在模拟器中手动安装 `apk/` 目录下的 3 个 APK。

**Q: 回复太频繁被风控？**
> 调大 `REPLY_COOLDOWN`（建议 8-15 秒）。

**Q: 不想用 AI，只用规则回复？**
> `LLM_API_KEY` 留空即可，会自动使用内置的规则引擎。

## 📄 License

MIT
