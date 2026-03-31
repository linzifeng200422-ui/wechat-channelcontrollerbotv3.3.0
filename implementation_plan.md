# 🎯 视频号场控机器人增加苹果手机(iOS)端口识别实现方案

用户要求在场控机器人 v3.2.0 的“端口”识别系统中加入对苹果手机的支持，使用提供的 `苹果控制接口v1.0.py`。为了使用户在网页控制台看到并能够与控制安卓类似地选择苹果手机进行控制，需要对现有的单一 ADB 强耦合进行架构抽象和接口适配。

> [!WARNING]
> 由于当前工程中的 `Responder` (回复逻辑)、`test_*` 调试脚本及运行生命周期重度依赖 `ADBController` 特有的方法（如 `screenshot`, `input_text`, `press_back`, `is_alive` 等），直接将其替换为原生的 `AppleDeviceController` 会导致大量“找不到方法”的崩溃。

因此，实施方案包含以下几个核心模块的修改：

## 1. 核心控制器抽象 & 引入苹果设备适配器

将 `苹果控制接口v1.0.py` 迁移至 `core/apple_controller.py`，并补齐与 `ADBController` 一致的关键接口（Duck Typing 适配），使其能够对前端及核心业务逻辑透明替换：

### [NEW] `core/apple_controller.py`
创建 `AppleDeviceController` 类，内部除保留原有 `go-ios` 隧道挂载与 `wda` 会话外，在此基础上实现必须的方法：
- **`screenshot() -> PIL.Image`**: 桥接 `self.client.screenshot()` 获取内存图。
- **`is_alive() -> bool`**: 发送状态检查。
- **`tap(x, y)`**: 已有绝对坐标点击。
- **`input_text(text) -> bool`**: 桥接 `wda` 的剪贴板输入或输入法键入。
- **`press_back()` / `press_enter()`**: 因为 iOS 无实体物理返回键，这里需实现为空操作或按需模拟手势。
- **获取设备列表 `get_all_online_devices()`**：通过 `go-ios list` 提取在线的设备 UDID。

## 2. API 与设备枚举入口的融合

将 `web/app.py` 中的单纯设备检测增强为双生态（ADB + iOS）混合检测。

### [MODIFY] `web/app.py`
- 在 `/api/detect` 路由中，除了调 `ADBController.get_all_online_devices()`，同时调用 `AppleDeviceController` 的设备搜索方法，将安卓与苹果的设备地址/UDID合并至候选列表（前端下拉框）。
- 修改启动判定逻辑 `_api_start_internal`：
   如果选择的 `device_id` 符合 UDID 格式（通常是长段纯16进制串带有减号如 `00008110-xxx`）则实例化 `AppleDeviceController` 并挂载 (`_adb = AppleController(...)`)，否则走原本的 `ADBController`。
- 修改资源清理 `_api_stop_internal`，当机器人停止运行时，触发 `_adb.disconnect()` 以确保优雅销毁 `go-ios` 隧道防止端口残留。

## 3. 兼容与异常兜底
- `test_` 文件如果是针对基础架构的调试可能不受影响，核心的 `app.py` 面向客户端的兼容由上述 Duck Typing 实现隐性适配。
- iOS 与安卓在输入文本后的软键盘收起等物理反馈存在差异，`Responder` 中的一些 `__send_physical` 等策略会保持兼容但如果发现异常可后续单独修正。

---

## 🙋‍♂️ 用户确认 (Open Questions)
> [!IMPORTANT]
> 1. **关于音频拾取**：当前真机使用了 `scrcpy --audio-source=output` 进行音频路由抓取以进行 ASR，但苹果系统不支持 `scrcpy`，iOS 上面通常需要物理接音频线或者后续专门做音频投屏。本次修改**是否重点只集中于：允许选择识别苹果设备并在UI上完成视觉与点击接入？**（音频方面可能暂时依赖 Mac 环境拾音 / 原生方案）
> 2. **WDA的依赖**：iOS 的自动化需要运行中手机端处于已使用 Xcode 安装了 WebDriverAgent (WDA) 的状态，若用户未部署则连接过程将会由于 `go-ios forward` 后握手失败而抛错弹出。这些报错我们将正常抛给页面以便你自行处理设备环境，本方案暂不包含自动一键安装 WDA 这一极其复杂的功能，此前提条件确认可行吗？

请确认上述实施方案，如果可行我将开始直接编写代码！
