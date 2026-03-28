"""
模拟完整运行链路：AppConfig -> Responder._get_llm_client -> LLM 调用
与 test_llm_connection.py 不同，这里模拟的是 responder.generate_reply 的完整路径
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config.settings import AppConfig
from core.responder import Responder

def test_full_chain():
  cfg = AppConfig.from_env()

  # 打印最终生效的配置
  print("=" * 50)
  print(f"LLM_API_KEY  : {cfg.LLM_API_KEY[:10]}..." if cfg.LLM_API_KEY else "LLM_API_KEY  : 空!")
  print(f"LLM_API_BASE : {cfg.LLM_API_BASE}")
  print(f"LLM_MODEL    : {cfg.LLM_MODEL}")
  print(f"ASR_API_KEY  : {cfg.ASR_API_KEY[:10]}..." if cfg.ASR_API_KEY else "ASR_API_KEY  : 空!")
  print("=" * 50)

  # 创建 Responder（不传 adb，只测 LLM）
  resp = Responder(app_config=cfg, adb=None)

  # 测试 _get_llm_client
  client = resp._get_llm_client()
  if client is None:
    print("❌ _get_llm_client() 返回 None! LLM 客户端根本没创建！")
    print("   可能原因: API Key 是空的或等于 'your_api_key_here'")
    return

  print(f"✅ LLM 客户端已创建 (base_url={client.base_url})")

  # 测试 generate_reply
  try:
    reply = resp.generate_reply(
      username="测试用户",
      message="今天这个东西怎么卖",
      sales_stage="PRICE_REVEAL",
      product_info="直播间主推爆款"
    )
    if reply:
      print(f"✅ generate_reply 成功！LLM 回复: {reply}")
    else:
      print("⚠️ generate_reply 返回了空字符串（LLM 可能没响应，降级到了规则引擎）")
  except Exception as e:
    print(f"❌ generate_reply 调用异常: {e}")

if __name__ == '__main__':
  test_full_chain()
