# 视频号场控机器人 v2.2.9 UI 测试诊断

## 当前状态
- **运行环境**：macOS + 2.2.9 版本 UI 界面 (已保留在后台运行，端口 8080)。
- **测试结果**：界面已成功启动，可以访问，但诊断出了严重底层代码架构回退与崩溃隐患。

## 上次做了什么
1. 在本地启动了 `v2.2.9` 的 `main_gui.py` Web UI（目前未退出）。
2. 核查了运行日志与 `app.py` 内部逻辑。
3. 发现 2.2.9 版本具有致盲级别的代码缺陷（核心崩溃、粗暴杀进程等）。

## 下一步具体操作
- 等待指令：根据当前的缺陷定位，决定是否要将 2.2.4 的正确代码逻辑全盘移植修复当前 2.2.9 的破损组件，或者直接退回 2.2.4 废弃本分支。

## 关键报错和技术决策
- **DashScope ASR 崩溃退流 (致命)**：`aiohttp` 面临 Unexpected WebSocket Close 时，抛出了未捕获的 `ClientConnectionResetError`，直接导致主程序的音频监听链路 `Speech recognition has stopped` 完全瘫痪。
- **Stop 指令破坏物理环境 (致命)**：`api_stop` 接口中使用了 `killall -9 SystemAudioDump`，会导致 macOS 系统级音频采集中断，阻断下一次运行的监听。
- **加密鉴权报错**：启动时抛出 `ERROR:config.settings:加密配置解密失败`，依赖 `try/catch` 强行 fallback 降级到 `.env` 明文。
- **作用域内脏变量污染**：`run_bot` 作为闭包函数被挂载了 `_exit_check_time` 等静态属性，并在 finally 中进行 `delattr` 清理，容易引起上下文冲突。
- **决策**：建议立即着手修复 `killall` 与 `Dashscope ASR` 两个毁灭性缺陷，否则 2.2.9 UI 点击停止或遇到偶发断网就会让整个系统死锁。
