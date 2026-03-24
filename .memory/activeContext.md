# 当前状态
v2.2.2 ADB 发送流 4 项缺口闭环修复已全部完成并通过验证。

# 上次做了什么
在 v2.2 基础上完成了 4 个核心改动：
1. `adb_controller.py`：__init__ 中 IP 前缀判定后追加 getprop 深度指纹探测，复用 _EMULATOR_FINGERPRINTS 表
2. `responder.py`：新增 CMD_ECHO_BURST_LIMIT=3 指令直通独立限流，连续3次后降级为普通消息
3. `responder.py`：send_reply 中发送成功后 85% 概率调用 _try_click_suggestion() 点击官方推荐气泡
4. `responder.py`：新增 _cleanup_emulator_residue() 方法，在模拟器发送失败/重试时 tap 屏幕上半区安全收起残留输入框

# 下一步具体操作
由用户在实际直播间中测试验证：设备判定、指令限流、气泡点击、模拟器残留清理

# 关键技术决策
- 深度指纹只在 IP 初判为真机时才执行（模拟器已确认则跳过），避免不必要的 ADB 调用
- 气泡点击概率 85%（用户指定），点击前随机等待 2~5 秒模拟真人
- 模拟器残留清理使用 tap(w//2, h*0.3) 而非 BACK，安全区域远离底部按钮
- 指令限流冷却周期 15 秒，超时后自动重置计数
