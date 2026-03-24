# 视频号场控机器人 状态跟踪

## 当前状态
- 项目主干线：v2.2
- 四步精修全部完成，代码验证通过。

## 上次做了什么
1. 验证确认精修1-4全部已在代码中落地：
   - 精修1: `core/responder.py` — `_do_send` 拆分为 `_send_physical` / `_send_emulator` 双轨路由
   - 精修2: `core/audio_listener.py` — code44 静音断连不计失败，等3秒静默重连
   - 精修3: `web/app.py` — 退出检测阈值提升至 ≥5 次
   - 精修4: `core/adb_controller.py` — `_adb_lock` 并发锁保护 `screenshot()` 和 `tap()`
2. 语法检查全部通过，已 commit。

## 下一步具体操作
- 可进行集成测试，验证多线程并发下 ADB 截图/点击的稳定性
- 根据用户反馈继续迭代其他功能

## 关键报错和技术决策
- **锁粒度设计**: `_adb_lock` 只包裹 `self._run()` 调用那一行（ADB subprocess 执行），不锁 PIL 解码和坐标计算，最小化阻塞时间
- **UIA2 不受锁影响**: `input_text()` 走 HTTP 请求（requests 库），不经过 ADB 管道，无需加锁
