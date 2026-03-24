# 当前上下文 (Active Context)

## 当前状态
- 根据用户要求，已针对“未落地第 3 点”（音频流情绪识别 SER）完成了解决方案调研。
- 结合 GitHub 业界开源实现以及本项目底层（FunASR / DashScope），输出了一套轻量级的情绪直通落地架构方案。

## 上次做了什么
- 针对 `responder.py` 的代码变迁做了一套极细改版复盘，并指出了高分屏下采样废除、上下文记忆无多轮抓取等未完全落地痛点。
- 随后使用内置工具调研了 GitHub 关于 Speech Emotion Recognition（SER）+ LLM 的联动，确认了采用 `SenseVoiceSmall` 平替 `Paraformer` 来白嫖原生情感打标的技术路线。

## 下一步具体操作
- 等待用户确认对该【情绪提取方案】的接受程度。
- 如果用户同意，可立刻编写实施代码，将 `AudioListener` 里的离线转录模型升级为支持情绪输出的模型。

## 关键报错和技术决策备忘
- 废弃挂载笨重的 Wav2vec2 方案，因为当前已有 `FunASR` 依赖。最优解是修改 `AutoModel` 的模型参数为 `SenseVoiceSmall`。
- 如果云端走 DashScope 长连接推送，目前 DashScope `paraformer-realtime-v2` 暂未提供原生情绪 tag，所以可能需要建立并行的本地特征捕获流。
