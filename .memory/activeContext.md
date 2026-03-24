# 当前上下文 (Active Context) — v2.2.4

## 当前状态
- v2.2.4 情绪感知版已完成全部代码改动并通过语法检查和单元测试
- 基于 v2.2.3 复制，新增 SenseVoice 情绪副通道 + VibeTracker 状态机 + LLM 温控双摄

## 上次做了什么
- 新建 `core/emotion_text.py`：str 子类，附加 .emotion 属性，完全向后兼容
- 新建 `core/vibe_tracker.py`：时间衰减滑动窗口 + 情绪×阶段二次校准映射表
- 修改 `core/audio_listener.py`：SenseVoice 副通道每 3 秒采样情绪，PCM 缓冲区同步，EmotionText 包装
- 修改 `core/responder.py`：Prompt 注入具体情绪语气指令 + Temperature 动态映射 (0.62~0.82)
- 修改 `main.py` + `web/app.py`：VibeTracker 单例创建、注入 Responder，前端 WebSocket 情绪推送

## 下一步具体操作
- 可选：接入真实 ADB 设备 + 直播间做 3 分钟集成测试
- SenseVoice 模型首次下载约 900MB，需联网
- 前端 index.html 可加情绪状态显示组件（已有 socketio emotion 事件推送）

## 关键技术决策备忘
- 采用「云端文字 + 本地情绪双轨架构」：不动 DashScope 主 ASR，SenseVoice 仅用于情绪标签
- EmotionText(str) 子类实现零侵入兼容：所有老 callback 签名不变
- VibeTracker 60 秒无更新自动回退 NEUTRAL，防止过期情绪污染
