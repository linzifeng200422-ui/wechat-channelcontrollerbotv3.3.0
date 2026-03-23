import os
import requests
import json

api_key = "sk-6aef2242703541f1853a177cb06b0953"
base_url = "https://coding.dashscope.aliyuncs.com/v1/chat/completions"

headers = {
    "Authorization": f"Bearer {api_key}",
    "Content-Type": "application/json"
}

data = {
    "model": "qwen3.5-plus",
    "messages": [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "你好，请回复'测试成功'"}
    ]
}

print("正在请求阿里云百炼 Coding Plan API...")
try:
    response = requests.post(base_url, headers=headers, json=data, timeout=10)
    response.raise_for_status()
    result = response.json()
    content = result["choices"][0]["message"]["content"]
    print(f"✅ 请求成功！API 返回内容: {content}")
except Exception as e:
    print(f"❌ 请求失败: {str(e)}")
    if 'response' in locals() and hasattr(response, 'text'):
        print(f"详细返回: {response.text}")
