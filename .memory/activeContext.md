# 视频号场控机器人 状态跟踪

## 当前状态
- 项目主干线：v2.2。ADB离线状态处理机制已精修加固。
- 当前进展：修复了 `test_v22_send.py` 中因 `ADBController` 初始化未捕获 `ConnectionError` 导致的抛错强制退出缺陷。测试脚本现可优雅处理离线状态；前端与后端的设备自动检测机制已验证可用。

## 上次做了什么
1. 在 `test_v22_send.py` 中增加了对 `ADBController` 初始化时 `ConnectionError` 和其他 `Exception` 的捕获机制。
2. 复查了 `core/adb_controller.py` 中的 `is_alive` 实现，确认机制无缺漏。 
3. 跑通了测试脚本，确认无设备时正常抛出友好提示，不再由于 traceback 导致意外中断。

## 下一步具体操作
- 等待用户连上 MuMu 或其他模拟器后，再跑 `adb shell getprop` 全量 dump，采集并充实 MuMu 等模拟器真实指纹。
- 模拟器连接后，再次运行 `test_v22_send.py` 以进行最终的发送链路验证。

## 关键报错和技术决策
- **报错**: 在无在线 ADB 设备时，运行 `test_v22_send.py` 触发 `ADBController` raise 的 `ConnectionError`。
- **决策**: 在调用链上层（特别是独立测试角本中）主动捕获该异常输出人类可读提示并 `return`，而并未修改框架底层的严格检查要求。
- **决策**: 用 `getprop` 属性指纹表识别模拟器品牌，替代端口猜测的方法。保留专属属性（如 `ro.mumu.version`）作为兜底。
