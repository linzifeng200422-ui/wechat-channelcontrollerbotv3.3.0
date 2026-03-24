# 当前上下文 (Active Context)

## 当前状态
- 已回复用户关于 `responder.py` 中 `ReplyGenerator`（现 `Responder`）模块的历次小迭代更新。
- 已输出 `responder.py` 最新的完整重构与多层降级脚手架结构解析。

## 上次做了什么
- 阅读了 `core/responder.py` 最新代码和 `git log` 定位具体重构内容。
- 分析出真机/模拟器双轨逻辑拆分、OCR 发送验证、后台预热和并发锁等核心演进点。

## 下一步具体操作
- 等待用户提出关于 `responder.py` 的下一步改进需求，或进行真机/模拟器效果实测反馈。

## 关键报错和技术决策备忘
- 发现旧版识别准确度差主要是未引入屏幕高分辨率下采样降级处理导致的（已更新宽>800px 自动 resize 720px）。
- 坚持保持 `_send_emulator` 物理机盲退防触发原则（零 BACK），`_send_physical` 三重 BACK 收键盘。
- OCR 结合并发控制 `_send_lock` 并使用双重验证（Double-check Locking 原理）防止时间差导致重发。
