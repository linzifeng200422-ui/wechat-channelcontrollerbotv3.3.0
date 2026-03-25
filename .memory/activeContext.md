# 当前上下文 (Active Context) — v2.2.4

## 当前状态
- 已修复 v2.2.4 物理真机场景下后端 170% CPU 吃满导致 WebSocket 瞬间断开的严重 Bug。

## 上次做了什么
- 发现 2.2.4 崩溃元凶：`AudioListener` 中读取 `scrcpy` 及 `SystemAudioDump` 音频流时，若遇到非 4 字节整数倍的微小数据碎片，会不断 `continue` 放弃读取但不阻塞，导致单核 CPU 瞬间 170% 爆满卡死。
- 修改 `core/audio_listener.py`：加入 `residue` 缓存合并机制排除了该死锁。
- 修改 `web/app.py`：为 SocketIO 增加 `async_mode="threading"`，防止未来可能被安装的 eventlet 与原生子进程引发管锁死。

## 下一步具体操作
- 等待在物理真机 + 真实直播间进行完整系统 3-5 分钟的长运测试。
- 如日志和 WebSocket 稳定，即意味着 2.2.4/2.2.5 可以彻底合入生产主干。

## 关键技术决策备忘
- 必须严格管控音频 PCM 字节对齐，绝不允许简单丢弃引发管道光转死循环。
- Web 框架多线程模式必须与 SocketIO 的 threading_mode 严格绑定匹配。
