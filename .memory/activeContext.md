# 视频号场控机器人 状态跟踪

## 当前状态
- 项目主干线：v2.2（main 分支）
- 精修1（发送逻辑真机/模拟器双轨拆分）已完成，`_do_send` 已拆为 `_send_physical` + `_send_emulator`
- 精修2（音频静音断连容灾）已完成，code44 不计入失败计数，3秒静默重连

## 上次做了什么
1. 确认精修1已存在：`core/responder.py` 第639行 `_do_send` 已为路由器，第663行 `_send_physical`、第743行 `_send_emulator` 双轨方法完整
2. 执行精修2：修改 `core/audio_listener.py` 的 `_ASRCallback.on_error`，增加 `silence_disconnect` 标记
3. 外层重连逻辑：code44 静音断连时等 3 秒后静默重连，`_cloud_failures` 计数器不递增
4. 语法检查通过，已 commit: `精修2: 音频静音断连容灾，code44不计失败`

## 下一步具体操作
- 精修3：退出检测参数微调（`web/app.py`）——阈值已是5次，需确认关键词和间隔
- 精修4：ADB 截图并发锁（`core/adb_controller.py`）

## 关键报错和技术决策
- code44 (NO_VALID_AUDIO_ERROR) 是阿里百炼在持续静音时的正常断开行为，不应触发 FunASR 降级
- 新增 `silence_disconnect` 布尔标记区分静音断连和真实错误，外层重连逻辑据此决定是否递增失败计数
