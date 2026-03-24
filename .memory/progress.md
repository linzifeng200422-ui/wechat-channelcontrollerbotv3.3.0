# 项目进度

- [x] (当前回顾阶段) 恢复和查找 2.1mumu 版核心分支逻辑。
- [x] 找到 `_temp_v2.1` 的 2.1mumu 版本并成功跑通稳定测试。
- [x] 查阅旧版本发送与音频收集策略并根据需要迁移。
- [x] 精修1: 发送逻辑真机/模拟器双轨拆分 (`core/responder.py`)
- [x] 精修2: 音频静音断连容灾，code44不计失败 (`core/audio_listener.py`)
- [ ] 精修3: 退出检测参数微调 (`web/app.py`)
- [ ] 精修4: ADB 截图并发锁 (`core/adb_controller.py`)
