# 当前上下文 (Active Context)

## 当前状态
- `core/listener.py` OCR 坐标探测逻辑已改造完成并 commit。

## 上次执行
- 新增 `_detect_danmu_region()` 方法：30 秒循环重试（每 3 秒一次，共 10 次），每次报告探测进度和失败原因
- 彻底去掉 `.env DANMU_REGION` 降级逻辑
- 新增 `_report()` 方法 + `on_status` 回调参数
- 简化 `_scan_danmu()` 为只读缓存坐标
- `start_listening()` 开头调用探测
- `web/app.py` 补挂 `core.listener` 日志到 SocketIO

## 下一步计划
- 用户确认后进行实际设备测试

## 关键技术决策
- 30 秒全部探测失败后 raise RuntimeError 而不是静默降级
- 探测日志同时通过 logger（推送到 UI）和 on_status 回调输出
