![微信视频号 AI 直播场控机器人 V3.3.0，语音识别、弹幕理解、自动回复](docs/v330/cover.jpg)

# 微信视频号 AI 直播场控机器人 · V3.3.0

这套工具在电脑上监听微信视频号直播，结合主播正在讲的内容或观众发来的弹幕，判断当前在介绍商品、公布价格还是解释售后，再决定是否通过手机发出一条简短的互动弹幕。

**使用场景是直播间公开互动。** 它不处理微信好友私聊或群聊。封面为场景示意，下面用一场服装直播说明它如何工作。

## 主播说了一句话，系统会怎么做？

> 主播拿起一件卫衣说，“给大家拉近一点，看一下袖口的走线。”

网页版把声音转成文字，结合当前销售阶段生成候选弹幕，例如“能看看领口吗？”。模型也可以选择跳过。如果刚发过类似内容，或距离上次发送太近，系统会放弃这一条，继续监听。

上面是流程示例。实际内容取决于识别结果、模型和配置。

## 业务流程 · 一条弹幕如何产生

![业务流程图。网页版由主播语音触发，命令行版由观众弹幕触发，两者共用销售阶段判断、回复生成和设备发送模块。](docs/v330/architecture.svg)

| 想做什么 | 从哪里启动 | 用什么生成回复 |
| --- | --- | --- |
| 跟随主播讲解，在浏览器看转写、阶段和发送记录 | [网页版](main_gui.py) | 最新一段主播语音转写和当前阶段 |
| 根据观众弹幕互动，同时参考主播讲到哪一步 | [命令行版](main.py) | 截图识别出的观众弹幕、当前阶段和配置的商品信息 |

## 模块架构 · 两个入口如何共用核心代码

从图顶端选一列往下看。**网页端用主播原话生成回复，命令行端用观众弹幕生成回复。** 两边都用语音更新销售阶段。图中箭头表示主要数据流，底栏列出配置、日志和外部依赖。

[![模块架构图。网页端通过语音回调传入主播原话，命令行端分别排队处理语音和截图弹幕。SalesStrategy 提供阶段，Responder 生成和过滤回复，DeviceController 通过 ADB 或 WDA 发送。](docs/v330/modules.svg)](docs/v330/modules.svg)

### 两个入口分别传什么数据？

- **网页端** · [main_gui.py](main_gui.py) 启动 [Flask 与 Socket.IO](web/app.py)。`handle_audio` 先取阶段快照，再用新转写更新阶段。因此触发阶段变化的那句话，仍可能按上一阶段生成回复。`try_send_reply` 在后台线程中直接调用发送方法。定时互动是另一条触发路径，图中省略。
- **命令行端** · [main.py](main.py) 启动五个工作线程。语音线程只负责提交转写，策略线程更新阶段。生成线程取出观众消息时才读取阶段，并加入 `PRODUCT_INFO`。发送线程消费生成结果。

<details>
<summary>查看三个命令行队列及其数据格式</summary>

| 队列 | 生产者 → 消费者 | 每项内容 | 容量 |
| --- | --- | --- | ---: |
| `asr_text_queue` | AudioListener → run_strategy_mock | 主播转写文本 | 100 |
| `danmu_queue` | DanmuListener → generate_reply_thread | 用户名、弹幕正文 | 1000 |
| `reply_task_queue` | generate_reply_thread → adb_sender_thread | 回复文本、生成时的阶段 | 100 |

`run_strategy_mock` 在这里实际调用 `SalesStrategy.update_from_asr`。尽管发送线程名称含有 adb，它通过 `Responder` 支持两类设备。

</details>

<details>
<summary>查看识别引擎、外部服务与本机依赖</summary>

| 模块 | 运行位置与职责 |
| --- | --- |
| [AudioListener](core/audio_listener.py) | 本机 FunASR 或云端 MiMo。网页端 iPhone 另走 [音频分片监视器](web/app.py)，通过 DashScope 转写。 |
| [DanmuListener](core/listener.py) | 命令行端在本机解析设备截图，过滤重复文本。iOS 优先使用 Vision，安卓及回退路径使用 [EasyOCR](core/ocr_service.py)。网页端的界面识字不触发观众弹幕回复。 |
| [SalesStrategy](core/sales_strategy.py) 与 [Responder](core/responder.py) | 通过配置的 OpenAI 兼容接口分别判断阶段、生成回复。前者可回退到正则匹配，后者可回退到规则话术。 |
| [DeviceController](core/device_factory.py) | 在本机选择 [Android 驱动](core/adb_controller.py) 或 [iOS 驱动](core/apple_device_controller.py)，操作运行微信的设备。 |
| [AppConfig](config/settings.py) 与 [setup_logger](utils/logger.py) | 从本机环境读取配置，日志输出到控制台。网页端另用 Socket.IO 推送日志和状态。 |

</details>

## 为什么要判断销售阶段？

同一句“能再讲讲吗”，在展示面料时可能指向商品细节，在介绍退换政策时则可能指向售后。系统根据主播近期的话判断阶段，模型判断失败时可用关键词规则补充。以下是代码中的 12 类阶段，主播可以随时切换话题。

| 直播环节 | 系统可识别的阶段 |
| --- | --- |
| 开场 | 01 悬念留人、02 互动打标签、03 挖掘痛点 |
| 讲解 | 04 提供方案、05 核心卖点与背书、06 实物展示 |
| 报价 | 07 价格对比、08 公布价格、09 叠加赠品 |
| 成交与售后 | 10 限时限量、11 引导下单、12 售后保障 |

## 系统怎样控制发送？

- **决定是否发言。** 模型可以返回 `SKIP`，调用异常时可以使用规则话术。网页版还提供定时互动配置，无语音输入时可能触发预设话术。
- **减少重复和冲突。** 系统检查近期发送内容，按销售阶段控制发送间隔，并通过发送锁避免多个任务同时操作设备。
- **在设备上执行。** 安卓真机或 MuMu 模拟器通过 ADB 操作，iPhone 通过 WebDriverAgent（WDA）操作。不同设备的定位和发送验证方式有差异。发送成功记录不能证明其他观众已看到弹幕。

## 本地运行与演示

建议先在获得授权的测试直播间验证。启动后程序可能真实发言，请标明自动化助手身份，避免冒充买家或虚构购买体验。接入外部语音和模型服务前，请确认音频和文字的处理权限。

1. 在 macOS 上准备 Python 环境，检查 [安装脚本](setup.sh) 和 [启动脚本](start.sh)。当前启动脚本使用 `/opt/homebrew/bin/python3`，请核对本机路径与依赖。
2. 安卓设备需能通过 ADB 连接。iPhone 需配置可访问的 WDA 和 USB 音频输入。登录微信并进入测试直播间。
3. 在本地 `.env` 配置设备类型、机器人昵称、语音识别服务和模型参数，具体字段见 [配置代码](config/settings.py)。不要提交密钥。
4. 运行 `./start.sh` 打开[本机控制台](http://localhost:8080)，确认设备和自动发送设置后再启动。服务默认监听所有网络接口，请限制面板访问范围。命令行模式单独运行 `python3 main.py`，避免两套入口同时操作同一设备。

<details>
<summary>开发者阅读顺序与旧版文档</summary>

| 模块 | 源码 |
| --- | --- |
| 浏览器控制台、语音回调、实时日志 | [web/app.py](web/app.py) |
| 设备选择与统一控制 | [core/device_factory.py](core/device_factory.py) |
| 收音、转写与截图识字 | [audio_listener.py](core/audio_listener.py) · [listener.py](core/listener.py) |
| 销售阶段判断与规则回退 | [sales_strategy.py](core/sales_strategy.py) |
| 生成、过滤、发送与结果检查 | [responder.py](core/responder.py) |

[查看 V2.0 原始说明](docs/v330/README-v2.md) · 仅供旧版配置排查，当前版本以源码为准。

</details>

本页按 V3.3.0 仓库源码整理，未做真机端到端复测。设备适配不代表多台设备可并发调度。

## 许可协议

MIT（沿用原项目说明）
