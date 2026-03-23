import os
import requests
import json

# 这是 OpenClaw 本地网关的 Token
gateway_token = "5660253643d561fbe375850cf9a66aa748aa1f2cc4bb6369"
# 走 OpenClaw 转发
base_url = "http://127.0.0.1:18789/v1/chat/completions"

headers = {
    "Authorization": f"Bearer {gateway_token}",
    "Content-Type": "application/json"
}

data = {
    # OpenClaw 要求的模型命名格式（provider/model_id）
    "model": "bailian/qwen3.5-plus", 
    "messages": [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "你好，请回复'测试成功'"}
    ]
}

print("正在通过 OpenClaw 本地网关 (127.0.0.1:18789) 请求阿里云百炼 API...")
try:
    response = requests.post(base_url, headers=headers, json=data, timeout=30)
    response.raise_for_status()
    result = response.json()
    content = result["choices"][0]["message"]["content"]
    print(f"✅ 请求成功！API 返回内容: {content}")
except Exception as e:
    print(f"❌ 请求失败: {str(e)}")
    if 'response' in locals() and hasattr(response, 'text'):
        print(f"详细返回: {response.text}")
