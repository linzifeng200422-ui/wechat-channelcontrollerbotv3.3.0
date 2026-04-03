import os
import sys
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from config.settings import AppConfig
from openai import OpenAI

def test_connection():
    try:
        config = AppConfig.from_env()
        print("=" * 60)
        print("🔧 LLM 连接测试 (小米大模型 MiMo-V2-Pro)")
        print("=" * 60)
        print(f"API Base: {config.LLM_API_BASE}")
        print(f"API Key : {config.LLM_API_KEY[:20]}{'...' if len(config.LLM_API_KEY) > 20 else ''}")
        print(f"Model   : {config.LLM_MODEL}")
        print("=" * 60)
        
        client = OpenAI(
            api_key=config.LLM_API_KEY,
            base_url=config.LLM_API_BASE,
        )
        
        print("\n📤 发送测试请求...")
        response = client.chat.completions.create(
            model=config.LLM_MODEL,
            messages=[{"role": "user", "content": "你好，请回复'收到'"}],
            max_tokens=10,
            timeout=15
        )
        
        reply = response.choices[0].message.content
        print(f"\n✅ 连接成功！")
        print(f"💬 LLM 回复: {reply}")
        print("\n📊 API 配置验证完成，可以正常使用。")
        return True
        
    except Exception as e:
        print(f"\n❌ 连接失败！异常信息: {str(e)}")
        print("\n🔍 故障排查（小米大模型）：")
        print("1. 确认小米大模型 API Key 是否正确且没有过期")
        print("2. 确认模型名称是否为 'MiMo-V2-Pro'")
        print("3. 确认 API 地址是否为 'https://token-plan-cn.xiaomimimo.com/v1'")
        print("4. 检查网络连接是否正常")
        print("5. 如有 403 错误，可能是 Key 权限问题，请重新获取或验证")
        return False

if __name__ == '__main__':
    success = test_connection()
    sys.exit(0 if success else 1)
