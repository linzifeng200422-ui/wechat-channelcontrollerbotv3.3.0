# 当前上下文 (Active Context)

## 当前状态
- 用户询问 `core/listener.py` 的小版本演进说明及现有的架构（脚手架）。
- 已通过 git commit 与 `core/listener.py` 源码完成了回顾分析。

## 上次执行
- 执行过 `git log -p core/listener.py` 查找该文件的历史改动点。
- 阅读了 `core/listener.py` 全部代码。
- 创建了 `.memory` 文件夹为之后提供 context 跟踪状态。

## 下一步计划
- 回答用户关于 `listener.py` 小改动历史与包含全自动坐标演算的类的脚手架结构解析。

## 关键技术决策 / 架构备忘
- `listener.py` 已包含自适应分辨率弹幕区域抓取（通过 OCR “聊一聊” 倒推区域），以及 `ImageFile.LOAD_TRUNCATED_IMAGES` 异常避坑方案。
- `DanmuListener` 内部采用 `OrderedDict` 控制 `self._seen_texts` 防止内存泄漏。
- 依赖 `EasyOCR` 执行提取，具备指数退避重连机制。
