# OpenClaw API 迁移说明 (v3.3.0)

## 📋 迁移总结

已成功将所有 LLM API 调用改为 **OpenClaw 兼容接口**。OpenClaw 提供统一的 OpenAI 格式接口，支持多个 LLM 提供商（阿里云百炼、OpenAI、DeepSeek 等）。

## 🔧 修改清单

### 1. **配置文件** (`config/settings.py`)
- ✅ 默认 `LLM_API_BASE` 改为 OpenClaw 本地网关：`http://127.0.0.1:18789/v1`
- ✅ 默认 `LLM_API_KEY` 改为 OpenClaw Token：`5660253643d561fbe375850cf9a66aa748aa1f2cc4bb6369`
- ✅ 默认 `LLM_MODEL` 改为 OpenClaw 模型格式：`bailian/qwen3.5-plus`

### 2. **弹幕回复模块** (`core/responder.py`)
- ✅ 更新 `_get_llm_client()` 文档注释，标识 OpenClaw 兼容性
- ✅ 添加日志记录 base_url 和 model，便于调试

### 3. **销售阶段推断**  (`core/sales_strategy.py`)
- ✅ 更新 `__init__()` OpenAI 客户端初始化，添加日志记录

### 4. **测试脚本**
- ✅ `test_llm_connection.py` - 增强异常提示和故障排查指南
- ✅ `test_full_chain.py` - 完整集成测试，支持多阶段 LLM 调用验证

### 5. **文档**
- ✅ `.env.example` - 更新为 OpenClaw 配置示例
- ✅ `README.md` - 更新 API 配置说明和模型名称格式
- ✅ `.env` - 更新实时配置为 OpenClaw 网关地址

## 🚀 使用方式

### 快速开始
```bash
# 确保 OpenClaw 本地网关已启动（127.0.0.1:18789）

# 测试 LLM 连接
python test_llm_connection.py

# 全流程集成测试
python test_full_chain.py

# 启动完整程序
./start.sh
```

### 配置不同的 LLM 提供商

编辑 `.env` 文件，修改 `LLM_MODEL`：

```bash
# 阿里云百炼 （推荐，免费额度多）
LLM_MODEL=bailian/qwen3.5-plus

# OpenAI
LLM_MODEL=openai/gpt-4

# DeepSeek  
LLM_MODEL=deepseek/deepseek-chat

# Anthropic Claude
LLM_MODEL=anthropic/claude-3-sonnet
```

> 💡 OpenClaw 网关会自动转发请求到对应的 LLM 服务商

## 📊 API 兼容性

OpenClaw 兼容 **OpenAI `/v1/chat/completions` 接口**，所以：

| 参数 | 说明 |
|------|------|
| `messages` | 同 OpenAI（支持 system/user/assistant 角色） |
| `model` | 格式：`provider/model_id`（OpenClaw 特有） |
| `temperature` | 0.0 ~ 2.0（同 OpenAI） |
| `max_tokens` | 输出最大 token 数 |

## 🧪 测试结果

### API 连接测试 ✅
```
API Base: http://127.0.0.1:18789/v1
Model   : bailian/qwen3.5-plus
✅ 连接成功！
```

### Responder 多阶段测试 ✅
所有 12 个销售阶段的回复生成均成功：
- HOOK_RETENTION (悬念留人)
- ENGAGEMENT_TAGGING (互动打标签)
- PAIN_POINT (痛点挖掘)
- ... *(全部 12 个)*

### SalesStrategy 阶段推断测试 ✅
LLM 可正确推断下一个销售阶段。

## 🔄 从旧配置迁移

如果之前使用其他 API（如 DashScope 直连或其他代理），只需在 `.env` 中更改三项：

```bash
# 旧配置（DashScope 直连）
# LLM_API_KEY=sk-xxx...
# LLM_API_BASE=https://dashscope.aliyuncs.com/compatible-mode/v1
# LLM_MODEL=qwen-plus

# 新配置（OpenClaw）
LLM_API_BASE=http://127.0.0.1:18789/v1
LLM_API_KEY=5660253643d561fbe375850cf9a66aa748aa1f2cc4bb6369
LLM_MODEL=bailian/qwen3.5-plus
```

## 🛠️ 故障排查

| 问题 | 原因 | 解决 |
|------|------|------|
| `连接失败: Connection refused` | OpenClaw 网关未启动 | 启动 OpenClaw 本地网关 |
| `Error: Unauthorized` | Token 不正确 | 检查 `.env` 中的 `LLM_API_KEY` |
| `Unknown model` | 模型名称格式错误 | 使用 `provider/model_id` 格式 |
| `超时 (timeout)` | 网络延迟或网关内存不足 | 增大超时时间或重启网关 |

## 📝 代码示例

### 直接调用（不依赖框架）
```python
from openai import OpenAI

client = OpenAI(
    api_key="5660253643d561fbe375850cf9a66aa748aa1f2cc4bb6369",
    base_url="http://127.0.0.1:18789/v1"
)

response = client.chat.completions.create(
    model="bailian/qwen3.5-plus",  # 支持切换不同模型
    messages=[
        {"role": "system", "content": "你是一个直播间弹幕回复机器人"},
        {"role": "user", "content": "这个产品怎么卖"}
    ],
    max_tokens=20
)

print(response.choices[0].message.content)
```

## 🎯 下一步

- [ ] 测试不同的 LLM 提供商是否正常工作
- [ ] 调整各阶段的 temperature 参数优化回复质量
- [ ] 监测 OpenClaw 网关的性能和稳定性
- [ ] 考虑添加本地 LLM 后备方案（如 Ollama）

---

**最后更新**: 2026-04-03  
**版本**: v3.3.0  
**状态**: ✅ 可投入生产
