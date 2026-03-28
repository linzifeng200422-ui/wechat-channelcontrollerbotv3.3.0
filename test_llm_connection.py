import os
import sys
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from config.settings import AppConfig
from openai import OpenAI

def test_connection():
    try:
        config = AppConfig.from_env()
        print(f"API KEY: {config.LLM_API_KEY[:8]}*****")
        print(f"Base URL: {config.LLM_API_BASE}")
        print(f"Model: {config.LLM_MODEL}")
        
        client = OpenAI(
            api_key=config.LLM_API_KEY,
            base_url=config.LLM_API_BASE,
        )
        
        response = client.chat.completions.create(
            model=config.LLM_MODEL,
            messages=[{"role": "user", "content": "你好，请回复'收到'"}],
            max_tokens=10
        )
        print("✅ 连通成功！LLM 回复:", response.choices[0].message.content)
    except Exception as e:
        print("❌ 连通失败！异常信息:", str(e))

if __name__ == '__main__':
    test_connection()
