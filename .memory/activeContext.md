# Active Context

## 当前状态
cmd_echo 指令跟随直通策略修复已完成并验证通过。

## 上次做了什么
- 扩展 `core/responder.py` 中 cmd_echo 正则为 5 个匹配模式（扣/打/刷/加、反向语序、来个/整个、文字指令、起来系列）
- 只匹配 message 最后一句，防止旧上下文误命中
- 新增 `_last_cmd_echo` 标记机制，指令直通结果绕过 silence_skip 和 dedup_memory
- 专项测试 27/27 全部通过

## 下一步具体操作
- 无待办事项，此任务已完成
- 后续版本可考虑：handle_audio 中加"指令优先通道"解决冷却期指令丢失问题

## 关键技术决策
- cmd_echo 优先级最高：在 generate_reply 入口处拦截，不走 LLM
- 通过实例属性 `_last_cmd_echo` 在 generate_reply 和 send_reply 之间传递指令标记
- 只匹配最后一句是因为 message 可能包含过去 5 句的拼接上下文
