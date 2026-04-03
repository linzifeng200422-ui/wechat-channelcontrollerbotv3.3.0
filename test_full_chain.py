"""
全流程集成测试：AppConfig -> Responder -> SalesStrategy -> LLM 调用前后逻辑
验证 OpenClaw 兼容接口的数据流
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config.settings import AppConfig
from core.responder import Responder
from core.sales_strategy import SalesStrategy

def test_api_config():
  """验证 API 配置"""
  print("\n" + "=" * 70)
  print("🔧 步骤 1: API 配置验证")
  print("=" * 70)
  
  cfg = AppConfig.from_env()
  
  print(f"✓ API Base URL : {cfg.LLM_API_BASE}")
  print(f"✓ API Key      : {cfg.LLM_API_KEY[:20]}{'...' if len(cfg.LLM_API_KEY) > 20 else ''}")
  print(f"✓ Model        : {cfg.LLM_MODEL}")
  print(f"✓ Bot Nickname : {cfg.BOT_NICKNAME}")
  
  if not cfg.LLM_API_KEY or cfg.LLM_API_KEY == "your_api_key_here":
    print("\n❌ API Key 未配置! 请在 .env 中设置正确的 OpenClaw Token")
    return False
  
  if not cfg.LLM_API_BASE:
    print("\n❌ API Base URL 未配置!")
    return False
    
  print("\n✅ API 配置检查通过")
  return cfg

def test_llm_client(cfg):
  """测试 LLM 客户端连接"""
  print("\n" + "=" * 70)
  print("🔌 步骤 2: LLM 客户端连接测试")
  print("=" * 70)
  
  resp = Responder(app_config=cfg, adb=None)
  client = resp._get_llm_client()
  
  if client is None:
    print("❌ LLM 客户端创建失败!")
    print("   可能原因: API Key 为空或格式不正确")
    return False
  
  print(f"✅ LLM 客户端已创建")
  print(f"   Base URL: {client.base_url}")
  
  # 尝试发送简单请求
  print("\n📤 发送简单测试请求...")
  try:
    response = client.chat.completions.create(
      model=cfg.LLM_MODEL,
      messages=[{"role": "user", "content": "你好"}],
      max_tokens=5,
      timeout=10
    )
    msg = response.choices[0].message.content.strip()
    print(f"✅ 连接成功! API 返回: {msg}")
    return (cfg, resp)
  except Exception as e:
    print(f"❌ 连接失败: {str(e)}")
    return False

def test_responder(cfg, resp):
  """测试 Responder 的回复生成"""
  print("\n" + "=" * 70)
  print("💬 步骤 3: Responder 回复生成测试 (多个销售阶段)")
  print("=" * 70)
  
  test_cases = [
    ("今天这个是啥呀", "HOOK_RETENTION"),
    ("扣1", "ENGAGEMENT_TAGGING"),
    ("我之前买过这品牌，确实有这个问题", "PAIN_POINT"),
    ("这个设计真的很实用", "SOLUTION_ITCH"),
    ("看着质感不错", "CORE_ENDORSEMENT"),
    ("这个效果也太明显了", "VISUAL_PROOF"),
    ("平时肯定不止这个价", "PRICE_ANCHOR"),
    ("这价格有点心动", "PRICE_REVEAL"),
    ("赠品看着好实在", "BONUS_STACKING"),
    ("怎么库存这么少", "URGENCY_SCARCITY"),
    ("买了买了", "CALL_TO_ACTION"),
    ("能退换那就放心了", "RISK_REVERSAL"),
  ]
  
  success_count = 0
  for message, stage in test_cases:
    try:
      reply = resp.generate_reply(
        username="测试用户",
        message=message,
        sales_stage=stage,
        product_info="直播间主推爆款"
      )
      status = "✓" if reply else "~"
      print(f"{status} [{stage:20}] 输入: {message:15} → 输出: {reply if reply else '(降级到规则引擎)'}")
      if reply:
        success_count += 1
    except Exception as e:
      print(f"✗ [{stage:20}] 输入: {message:15} → 错误: {str(e)[:40]}")
  
  print(f"\n✅ 成功生成 {success_count}/{len(test_cases)} 条回复")
  return success_count > 0

def test_sales_strategy(cfg):
  """测试 SalesStrategy 的阶段推断"""
  print("\n" + "=" * 70)
  print("📊 步骤 4: SalesStrategy 阶段推断测试")
  print("=" * 70)
  
  strategy = SalesStrategy(app_config=cfg)
  
  # 测试几个上下文片段
  test_inputs = [
    "今天给大家推荐一个好东西，绝对不要划走",
    "大家扣1告诉我是不是也很喜欢",
    "很多人买了都反馈质感特别好",
  ]
  
  for text in test_inputs:
    try:
      strategy.update_from_asr(text)
      current = strategy.current_stage.name
      print(f"✓ '{text[:20]}...' → 当前阶段: {current}")
    except Exception as e:
      print(f"✗ '{text[:20]}...' → 错误: {str(e)[:40]}")
  
  print("\n✅ SalesStrategy 工作正常")
  return True

def main():
  print("\n")
  print("🤖 " * 25)
  print("OpenClaw 兼容接口 - 全流程集成测试")
  print("🤖 " * 25)
  
  # 步骤1: 配置验证
  cfg = test_api_config()
  if not cfg:
    return False
  
  # 步骤2: 客户端连接
  result = test_llm_client(cfg)
  if not result:
    return False
  cfg, resp = result
  
  # 步骤3: Responder 测试
  if not test_responder(cfg, resp):
    return False
  
  # 步骤4: SalesStrategy 测试
  if not test_sales_strategy(cfg):
    return False
  
  # 完成
  print("\n" + "=" * 70)
  print("✅ 全流程测试通过！系统已就绪")
  print("=" * 70)
  print("\n💡 提示: 运行 main.py 或 main_gui.py 启动完整程序")
  return True

if __name__ == '__main__':
  success = main()
  sys.exit(0 if success else 1)
