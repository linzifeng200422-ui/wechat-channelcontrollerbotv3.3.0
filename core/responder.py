"""
responder.py — 基于 ADB + LLM 的微信视频号直播弹幕智能回复

发送流程（多级降级 + 防漏验证）：
  1. UIA2 节点扫描定位「聊一聊」→ OCR 截屏定位 → 硬配置坐标兜底
  2. UIA2 剪贴板粘贴中文 → 检查返回值
  3. UIA2 节点扫描定位「发送」→ OCR 截屏定位 → 硬配置坐标兜底
  4. 像素差对比验证 → 暴击补偿重试 → 强制 back 破局
  失败自动重试 1 次

回复生成（三级降级）：
  1. LLM 智能回复（含销售阶段 + 商品上下文 Prompt）
  2. 关键词规则匹配引擎
  3. 12 销售阶段兜底话术池随机抽取
"""
import os
import random
import time
import threading
import re
import subprocess
from collections import deque
from datetime import date

import numpy as np
import cv2
from openai import OpenAI

from config.settings import AppConfig
from core.adb_controller import ADBController
from core.ocr_service import OCRService
from core.cv_service import CVService
from utils.logger import setup_logger

logger = setup_logger(__name__)

# 截图比较时取屏幕底部 1/5 区域，键盘弹出/消失会导致该区域大幅变化
_BOTTOM_RATIO = 0.2
# 像素变化阈值：底部区域平均像素差 > 此值 → 认为界面发生了变化
_PIXEL_DIFF_THRESHOLD = 15

# 针对 12 个销售阶段配置不同的弹幕冷却时间（秒）
# key 与 SalesStage 枚举名对齐，作为「一个真实粉丝」的合理发言间隔，避免过快被判定为水军
_STAGE_COOLDOWN_MAP = {
    "HOOK_RETENTION": 5,        # 悬念留人（不怎么说话）
    "ENGAGEMENT_TAGGING": 5,    # 互动打标签
    "PAIN_POINT": 5,            # 痛点挖掘
    "SOLUTION_ITCH": 4,         # 提供方案
    "CORE_ENDORSEMENT": 4,      # 核心卖点
    "VISUAL_PROOF": 4,          # 场景验货
    "PRICE_ANCHOR": 3,          # 竞品对比
    "PRICE_REVEAL": 3,          # 破底价
    "BONUS_STACKING": 3,        # 赠品叠加
    "URGENCY_SCARCITY": 2,      # 限时限量（开始活跃）
    "CALL_TO_ACTION": 2,        # 逼单倒数（最活跃）
    "RISK_REVERSAL": 3,         # 售后兜底
}

# 策略2：各阶段沉默概率（0~1），模拟真人偶尔走神不说话
# 注意：概率不能太高，否则结合 ASR 间歇（阶段频繁重置到 HOOK）会导致完全不发言
_STAGE_SKIP_PROB = {
    "HOOK_RETENTION": 0.15,     # 15% 偶尔走神
    "ENGAGEMENT_TAGGING": 0.1,
    "PAIN_POINT": 0.1,
    "SOLUTION_ITCH": 0.1,
    "CORE_ENDORSEMENT": 0.1,
    "VISUAL_PROOF": 0.1,
    "PRICE_ANCHOR": 0.1,
    "PRICE_REVEAL": 0.05,
    "BONUS_STACKING": 0.05,
    "URGENCY_SCARCITY": 0.05,   # 高潮期几乎不跳过
    "CALL_TO_ACTION": 0.05,
    "RISK_REVERSAL": 0.1,
}

# 12 个销售阶段的兜底话术池（在无网络/无大模型时随机抽取，每阶段20条起）
# key 与 SalesStage 枚举名对齐
_STAGE_FALLBACK_POOL = {
    "HOOK_RETENTION": [
        "哇今天讲什么好东西", "刚好刷到，看看", "这是啥品种呀", "这个看起来有点意思", "这颜值绝了",
        "先观望一下", "刚进来，主播再说遍", "这东西实用吗", "感觉好高级的样子", "有点心动了",
        "看着质感不错", "想看实物细节", "主播再展示一下呗", "这个是什么材质的啊", "好特别的设计"
    ],
    "ENGAGEMENT_TAGGING": [
        "1", "扣1了", "想要想要", "点赞啦", "已分享",
        "想要这个！", "关注主播啦", "怎么买呀", "求个福袋", "看看我看看我",
        "想要", "来了来了", "1111", "点赞点赞", "互动一波"
    ],
    "PAIN_POINT": [
        "太真实了，我之前买的就坏了", "确实有这个烦恼", "之前踩过坑，心累", "对对对，深有体会", "说中我痛点了",
        "以前买的都不好用", "扎心了", "遇到过同样的问题", "确实不好挑", "这问题怎么破"
    ],
    "SOLUTION_ITCH": [
        "这个设计绝绝子", "竟然还能这么用", "感觉能解决大问题", "这个功能好实用", "好神奇啊",
        "长在我的审美上了", "这个可以有", "看着很省事", "懒人福音呀", "能近点看看吗"
    ],
    "CORE_ENDORSEMENT": [
        "用料好扎实", "细节做得很到位", "这质感没得说", "不愧是大牌平替", "看着质量真不错",
        "近看真的很精细", "这做工绝了", "我看得很清楚，挺好", "品质看着在线", "买过别家的没这个好"
    ],
    "VISUAL_PROOF": [
        "这也太好看了吧", "送人倍有面子", "实物原来这么美", "看着就好诱人", "日常用太合适了",
        "放办公室刚刚好", "这效果也太明显了", "这也太搭了吧", "好想马上拥有", "我感觉我能天天用"
    ],
    "PRICE_ANCHOR": [
        "平时肯定不止这个价", "实体店看好贵", "这做工卖这个价算良心了", "省吃俭用也想买", "赚到了感觉",
        "比我想象的便宜", "性价比确实高", "这牌子平时不怎么打折", "看着像几百块的", "这波不亏"
    ],
    "PRICE_REVEAL": [
        "这价？真的假的", "太划算了吧", "这价格有点心动", "这波羊毛我要薅", "绝了这价",
        "不敢相信", "我要买我要买", "这价格爱了爱了", "太香了吧", "这个价可以试错"
    ],
    "BONUS_STACKING": [
        "还送这么多呀", "赠品看着好实在", "一套下来挺值的", "大方啊主播", "赠品我都想要",
        "这也太丰盛了吧", "买一送N吗", "赠送的这些正好用得上", "感觉捡到宝了", "加量不加价"
    ],
    "URGENCY_SCARCITY": [
        "怎么库存这么少", "啊？就剩这点了？", "我要去拍了", "纠结了一下差点没抢到", "还有吗还有吗",
        "刷新就没库存了...", "吓得我赶紧下单", "这掉得也太快了吧", "还能加点库存吗", "太难抢了吧"
    ],
    "CALL_TO_ACTION": [
        "买来试试看", "忍不住下了单", "已拍，期待收货", "买了买了", "直接拿下",
        "给自己买个礼物", "先拍为敬", "已经买好啦", "下单成功", "给自己安排上了"
    ],
    "RISK_REVERSAL": [
        "能退换那就放心了", "有运费险可以盲入", "售后有保障就行", "这服务可以的", "打消了我的顾虑",
        "这下可以闭眼入了", "试错成本为0", "那我也来试试", "感觉挺靠谱", "买来试试先"
    ],
}


def _screen_changed(img_before, img_after, region_ratio=_BOTTOM_RATIO) -> bool:
  """
  比较两张截图的底部区域，判断界面是否发生了明显变化

  键盘弹出/消失、输入框出现/消失都会导致底部大面积像素变化
  """
  if img_before is None or img_after is None:
    return False
  try:
    arr1 = np.array(img_before)
    arr2 = np.array(img_after)
    # 取底部区域
    h = arr1.shape[0]
    y_start = int(h * (1 - region_ratio))
    crop1 = arr1[y_start:, :, :3].astype(float)
    crop2 = arr2[y_start:, :, :3].astype(float)
    # 尺寸不一致时跳过比较
    if crop1.shape != crop2.shape:
      return False
    diff = np.mean(np.abs(crop1 - crop2))
    logger.debug("底部区域像素差: %.1f (阈值 %d)", diff, _PIXEL_DIFF_THRESHOLD)
    return diff > _PIXEL_DIFF_THRESHOLD
  except Exception as e:
    logger.debug("截图比较异常: %s", e)
    return False


class Responder:
  """基于 ADB + LLM 的直播间智能弹幕回复"""

  # 防封：每日最大发送条数（超限后自动停发，防止被标记为水军）
  DAILY_SEND_LIMIT = 200
  # 防封：连续发送多少条后触发冷却翻倍
  CONSECUTIVE_THRESHOLD = 5
  # 防封：指令直通（扣1/刷起来等）连续上限，超过后降级为普通消息恢复沉默/去重
  CMD_ECHO_BURST_LIMIT = 3
  CMD_ECHO_COOLDOWN = 15  # 指令冷却周期（秒），超过此时间重置计数

  def __init__(self, app_config: AppConfig = None, adb=None):
    if app_config is None:
        app_config = AppConfig.from_env()
    self.config = app_config
    self.persona = self.config.BOT_PERSONA
    self._last_reply_time = 0.0
    self.adb = adb
    
    # 策略开关：前端 UI 会注入配置到此字典，默认全部开启
    self._strategy_switches = {
        "cmd_echo": True,
        "jitter_delay": True,
        "silence_skip": True,
        "dedup_memory": True,
        "emotion_follow": True,
        "typo_humanize": True,
        "screen_aware": True,
    }
    
    # 指令直通标记：generate_reply 命中指令后标记，send_reply 中绕过沉默/去重
    self._last_cmd_echo = False
    # 指令直通独立限流：防止高频带节奏主播导致连续密集扣1暴露机器人
    self._cmd_echo_count = 0
    self._cmd_echo_last_time = 0.0
    
    # 策略3：发送历史环形缓冲区，防止发送极度类似的话术
    self._sent_history = deque(maxlen=10)

    # 并发发送锁（防止多个线程同时调用 do_send 导致 ADB 抢占、像素差验证错乱）
    self._send_lock = threading.Lock()

    # ====== 全局共享 OCR 服务 ======
    self._ocr_service = OCRService.get_instance()

    # 坐标缓存：记住上次 OCR 成功定位到的按钮坐标，下次直接复用谱过 OCR
    # 格式: {"key": {"pos": (x, y), "ts": time.time()}}
    # 缓存 TTL: 5分钟，超过后强制重新 OCR（防止直播间切换场景后坐标漂移）
    self._cached_pos: dict[str, dict] = {}
    # UIA2 盲区标记：微信直播间的 UI 树是空的，首次确认后直接跳过 UIA2 省 3-5s
    self._uia2_blind = False

    # 【新增】永久预热坐标：记录每一次首通 OCR 获取的关键系统坐标，供 OCR 未找到时极速盲点。
    self._permanent_fallback: dict[str, tuple] = {}
    self._cv_service = CVService.get_instance()

    # LLM 客户端对象与当前缓存的 Key
    self._client = None
    self._cached_api_key = None

    # ===== 防封：每日消息计数 =====
    self._daily_count = 0
    self._daily_date = date.today()

    # ===== 防封：连续发送计数 + 冷却递增 =====
    # 连续发 N 条后冷却翻倍，空闲 15 分钟后重置
    self._consecutive_sends = 0
    self._last_consecutive_reset = time.time()

    # ====== 情绪感知已移除（v3.0.0） ======
    # LLM 客户端对象与当前缓存的 Key
    self._client = None
    self._cached_api_key = None

    # ===== v3.0.0: 直播间固定人设（UI 可选，0=随机） =====
    _personas = [
        ("【羊毛党/跟风小白】", "容易被煽动情绪，一听限量就着急。口头禅：没抢到、急急急、还有吗。买东西容易随大流。"),
        ("【细节控/挑剔精】", "买东西很谨慎，总怀疑主播在忽悠。常常挑刺或者质问关键痛点：色差、起球、保修、管用吗？"),
        ("【捧场老粉/气氛组】", "性格活泼外向，喜欢发夸张的词活跃气氛，偶尔和主播客套闲聊。"),
        ("【犹豫纠结型】", "想买又怕踩坑，喜欢问大家意见：到底好不好啊？哪个颜色好？"),
    ]
    persona_idx = int(getattr(self.config, 'PERSONA_INDEX', 0) or 0)
    if 1 <= persona_idx <= 4:
      self._live_persona = _personas[persona_idx - 1]
      logger.info("人设选择: %s", self._live_persona[0])
    else:
      self._live_persona = random.choice(_personas)
      logger.info("人设随机: %s", self._live_persona[0])

  def _get_llm_client(self):
    """延迟并动态实例化 OpenAI/OpenClaw 兼容客户端，当 API Key 改变时自动重建
    
    支持后端：
    - OpenClaw 本地网关（127.0.0.1:18789）
    - OpenAI 官方 API
    - DashScope / DeepSeek / Anthropic 等 OpenAI 兼容接口
    """
    current_key = self.config.LLM_API_KEY
    if not current_key or current_key == "your_api_key_here":
      return None

    if self._client is None or self._cached_api_key != current_key:
      logger.info("动态初始化或重建 AI 客户端 (base_url=%s, model=%s)", 
                  self.config.LLM_API_BASE, self.config.LLM_MODEL)
      self._client = OpenAI(api_key=current_key, base_url=self.config.LLM_API_BASE)
      self._cached_api_key = current_key

    return self._client

  def generate_reply(self, username: str, message: str, sales_stage: str = "默认阶段", product_info: str = "当前主推品") -> str:
    """
    结合 LLM 人设生成智能回复
    注：username 参数为兼容遗留接口保留，在新版真实消费者 prompt 中不再送入 LLM，仅用于日志
    """
    logger.info("收到 [%s]: %s (阶段: %s)", username, message, sales_stage)

    # 策略7：指令跟随直通（正则拦截），取决于UI开关
    if self._strategy_switches.get('cmd_echo', True):
        # v3.0.0: 直接用完整文本匹配（不再 rsplit 切片，中文无空格切片反而破坏语义）
        text = message.strip()
        _CN_DIGIT_MAP = str.maketrans('一二三四五六七八九十', '1234567890')

        # v3.0.0: 所有模式加前后限定，减少误触发
        # 规则：触发词必须紧挨着数字/关键词，且数字不超过3位（防"扣了300块钱"误触）

        # 模式1：「扣/打/刷」+ 可选间隔词 + 1~3位数字
        #   ✅ 匹配：扣1、扣个1、刷一波666、公屏扣个1
        #   ❌ 不匹配：扣了三块、加三分、打了个电话
        m1 = re.search(r'[扣打刷][个了一下波\s]{0,3}([一二三四五六七八九十\d]{1,3})\b', text)
        # 模式2：「把X扣/打/刷在」
        m2 = re.search(r'把\s*([一二三四五六七八九十\d]{1,3})\s*[扣打刷]', text)
        # 模式3：「来个/来波/整个」+ 1~3位数字
        m3 = re.search(r'[来整][个波]\s*([一二三四五六七八九十\d]{1,3})', text)
        # 模式4：文字指令「扣+关键词」（仅限短词，防"扣人心弦"等误触）
        m4 = re.search(r'扣[个了一下\s]*(已拍|想要|需要|已关注|买了|抢到了|收到了)', text)
        # 模式5：数字+「扣起来/刷起来」
        m5 = re.search(r'([一二三四五六七八九十\d]{1,3})\s*[扣刷打]起来', text)

        cmd_match = m1 or m2 or m3
        if cmd_match:
            raw = cmd_match.group(1)
            result = raw.translate(_CN_DIGIT_MAP)
            logger.info("⚡ 命中指令直通(数字)，直接回复: %s", result)
            self._last_cmd_echo = True
            return result
        if m4:
            result = m4.group(1)
            logger.info("⚡ 命中指令直通(文字)，直接回复: %s", result)
            self._last_cmd_echo = True
            return result
        if m5:
            raw = m5.group(1)
            result = raw.translate(_CN_DIGIT_MAP) if raw else "1"
            logger.info("⚡ 命中指令直通(起来)，直接回复: %s", result)
            self._last_cmd_echo = True
            return result

    # 1. LLM 智能回复
    client = self._get_llm_client()
    if client:
      try:
        dynamic_temp = 0.85
        pure_message = str(message)

        # v3.0.0: 使用固定人设（一轮直播一个性格，不再每条弹幕随机换）
        chosen_persona = self._live_persona

        # v3.0.0: 销售阶段描述映射，让 LLM 理解当前阶段的含义
        _STAGE_DESC = {
            "HOOK_RETENTION": "主播正在暖场/讲悬念，用好奇心留人",
            "ENGAGEMENT_TAGGING": "主播正在引导互动（扣1、点赞、关注）",
            "PAIN_POINT": "主播正在讲消费者的痛点和困扰",
            "SOLUTION_ITCH": "主播正在展示产品如何解决痛点",
            "CORE_ENDORSEMENT": "主播正在强调核心卖点和品质",
            "VISUAL_PROOF": "主播正在实物展示/验货",
            "PRICE_ANCHOR": "主播在做竞品对比，铺垫价格",
            "PRICE_REVEAL": "主播正在报破底价，制造惊喜",
            "BONUS_STACKING": "主播正在叠加赠品，制造超值感",
            "URGENCY_SCARCITY": "主播正在制造紧迫感，说库存不多了/马上抢完",
            "CALL_TO_ACTION": "主播正在逼单倒数，催大家下单",
            "RISK_REVERSAL": "主播在讲售后保障，打消顾虑",
        }
        stage_desc = _STAGE_DESC.get(sales_stage, sales_stage)

        context_prompt = (
            f"你是一个真实的电商直播间观众，当前正在用手机看直播。\n"
            f"【你的真实人设】\n"
            f"{chosen_persona[0]}：{chosen_persona[1]}\n\n"
            f"【直播间当前状态】\n"
            f"- 销售阶段: {sales_stage}\uff08{stage_desc}\uff09\n"
            f"- 商品信息: {product_info}\n\n"
            f"【你的互动策略】\n"
            f"\u7d27\u5bc6\u987a\u5e94\u5f53\u524d销售阶段\uff0c\u57fa\u4e8e\u4eba\u8bbe\u81ea\u7136\u53d1\u95ee\u6216\u4e92\u52a8\u3002\n"
            f"绝不脱离你的【真实人设】基调。\n\n"
            f"【判断规则】\n"
            f"如果直播间内容不需要回复（如简短确认、过渡语句、无关内容），只输出 SKIP。\n"
            f"只有当内容有明确回复价值时（提问、介绍卖点、报价格、制造紧迫感等），才输出弹幕。\n\n"
            f"【拟真化约束】\n"
            f"1. 最大不超过 12 个字，越简短越真实。\n"
            f"2. 不许用句号或逗号，可以用少量感叹号或问号。\n"
            f"3. 必须口语化，多用语气词（咯、啊、呢、呀），杜绝书面语。\n"
            f"4. 直接输出弹幕内容，不要带任何前缀。\n"
        )

        response = client.chat.completions.create(
          model=self.config.LLM_MODEL,
          messages=[
            {"role": "system", "content": context_prompt},
            {"role": "user",
             "content": f"直播间内容：\u201c{pure_message}\u201d\n作为{chosen_persona[0]}消费者，自然回一句弹幕（12字内），或输出 SKIP："}
          ],
          max_tokens=20,
          temperature=dynamic_temp
        )
        raw_content = response.choices[0].message.content.strip()
        # 提取最终回复：过滤掉 MiniMax/o3/o4 等模型的思考过程标签
        # 格式: "...</think>\n\nfinal answer" 或 "...</think> final answer"
        if '</think>' in raw_content:
            # 取 之后的内容作为最终回复
            parts = raw_content.split('</think>')
            reply = parts[-1].strip()
        else:
            reply = raw_content
        reply = reply.strip('"\'\u201c\u201d\u2018\u2019')
        # v3.2.0: LLM 判断跳过
        if reply.upper() == "SKIP":
          logger.debug("LLM 判断跳过，无需回复: %s", pure_message[:30])
          return ""
        # v3.0.0: LLM 返回质量检查
        if len(reply) > 15 or len(reply) < 2 or "弹幕" in reply or "：" in reply or "作为" in reply:
            logger.warning("LLM 返回质量不佳: %s，降级到规则", reply)
            return self._humanize(self._rule_based_reply(message, sales_stage))
        logger.debug("LLM 回复(阶段: %s): %s", sales_stage, reply)
        return self._humanize(reply)
      except Exception as e:
        logger.error("LLM 调用失败，降级到本地规则: %s", e)

    # 2. 本地规则兜底
    return self._humanize(self._rule_based_reply(message, sales_stage))

  def _humanize(self, text: str) -> str:
    """策略5：低概率对文本做微扰，添加语气词或去标点，模拟真人打字不规范习惯"""
    if not self._strategy_switches.get('typo_humanize', True):
        return text

    # 85% 概率不做任何处理，避免画蛇添足
    if random.random() > 0.15:
        return text

    # v3.0.0: 对极短文本（≤2字如"扣1"）不做处理，避免变形
    if len(text) <= 2:
        return text

    mutations = [
        lambda t: t.rstrip('。！？~，'),           # 去标点
        lambda t: t + random.choice(['啊','呀','哦','嘞','噢','哈']),  # 加语气词
        lambda t: t[0] + t if len(t) > 3 and random.random() > 0.5 else t,  # 首字重复（≥4字才触发）
    ]
    try:
        return random.choice(mutations)(text)
    except Exception:
        return text

  def _is_too_similar(self, new_reply: str) -> bool:
    """策略3：Jaccard相似度查重，避免重复发言暴露机器人身份"""
    if len(new_reply) <= 1: # 扣1 这种不算重复
        return False
        
    s1 = set(new_reply)
    for old in self._sent_history:
        s2 = set(old)
        similarity = len(s1 & s2) / max(len(s1 | s2), 1)
        if similarity > 0.6:  # 字符级重合度超过 60% 判定为相似
            return True
    return False

  @staticmethod
  def _rule_based_reply(message: str, sales_stage: str = "默认阶段") -> str:
    """锚定式规则引擎（LLM 降级兜底），多条随机避免重复暴露水军痕迹"""
    # 1. 犹豫不决型 → 探究与纠结
    hesitate = [
      (["太贵", "贵了", "便宜", "价格", "性价比"], [
          "有点小贵呀，再蹲蹲看", "这价格能再少点吗主播", "感觉有点贵，纠结", "性价比高吗大家觉得", "等个发车好价"
      ]),
      (["好用吗", "值不值", "值吗", "划算", "效果好不好"], [
          "有谁收到用过的说说吗", "这个好用不？", "纠结没用过不知道行不行", "一直在观望，好不好呀", "有人踩过坑吗，求真实评价"
      ]),
      (["别人家", "别家", "其他家", "同款"], [
          "我之前买过别家的不太行", "这家质量会更好吗", "对比了好几家看晕了", "买过别家的不行，想试试这个", "这家靠谱吗"
      ]),
    ]
    # 2. 明确需求型 → 问细节
    intent = [
      (["怎么卖", "多少钱", "价格", "几号链接", "买哪个"], [
          "主播这个怎么卖呀", "是几号链接？", "价格能再给力点不", "哪个颜色好看推荐下", "想要，在哪看链接"
      ]),
      (["发什么快递", "快递", "包邮", "几天能到"], [
          "发什么快递呢", "几天能收到呀急用", "包不包邮啊", "能不能发顺丰", "急件，能发快点吗"
      ]),
      (["发货", "什么时候", "多久到", "安排发货"], [
          "今天拍今天能发吗", "最快什么时候能发走", "能帮忙加急发货吗", "大概几天到呀", "拍了什么时候发"
      ]),
      (["有没有", "有XX", "有黑色", "有白色", "尺码", "适合"], [
          "还有其他颜色吗", "偏胖能穿吗主播", "尺码准不准？", "有适合我的码吗", "平时穿M这个拍多大"
      ]),
      (["怎么买", "怎么下单", "在哪买", "链接在哪", "购物车"], [
          "没看到链接呀", "怎么拍啊", "是拍一发多少", "是这个链接吗", "在哪里看"
      ]),
    ]
    # 3. 凑热闹型 → 真实感受
    vibe = [
      (["好看", "好不好", "怎么样", "漂亮", "绝绝子"], [
          "我也觉得好看", "这颜值绝了呀", "审美到位", "看着是挺不错的", "心动了怎么办"
      ]),
      (["厉害", "666", "牛", "nb", "顶"], [
          "主播好厉害", "哈哈哈太强了", "学到了学到了", "这个设计很巧啊", "今天长见识了"
      ]),
      (["哈哈", "笑死", "可爱", "有意思"], [
          "哈哈哈有意思", "笑发财了我", "主播太搞笑了", "氛围真好", "很有意思"
      ]),
    ]
    # 4. 质量/正品 → 谨慎跟风
    trust = [
      (["质量", "正品", "假的", "靠谱吗", "保真"], [
          "质量真有这么神吗", "有售后吗质量不好包退不", "靠不靠谱呀有点虚", "质量过关的话想入", "怕踩雷先看看大家怎么说"
      ]),
    ]

    for group in [hesitate, intent, vibe, trust]:
      for keywords, replies in group:
        if any(kw in message for kw in keywords):
          reply = random.choice(replies)
          logger.debug("规则匹配 [%s]: %s", keywords[0], reply)
          return reply

    # 如果没匹配上特定问题，且处于 12 阶段之一，则随机抽取一条阶段神回复兜底
    if sales_stage in _STAGE_FALLBACK_POOL:
      reply = random.choice(_STAGE_FALLBACK_POOL[sales_stage])
      logger.debug("阶段兜底匹配 [%s]: %s", sales_stage, reply)
      return reply

    # 没匹配且不在 12 阶段中，不回防暴露
    return ""

  def _find_button_pos(self, img, keyword: str) -> tuple | None:
    """
    用 OCR 在截图上定位按钮文字的中心坐标
    
    优化策略：调用全局 OCR 服务，只扫描屏幕底部 40% 区域（从50%优化）
    返回的坐标已换算回全屏绝对坐标
    """
    if img is None:
      return None
    try:
      pos = self._ocr_service.find_keyword_center(img, [keyword], y_start_ratio=0.6)
      if pos:
        logger.debug("OCR 定位 '%s' → (%d, %d)", keyword, pos[0], pos[1])
        # 缓存成功坐标，带时间戳实现 TTL 期限
        self._cached_pos[keyword] = {"pos": pos, "ts": time.time()}
        return pos
    except Exception as e:
      logger.debug("OCR 定位 '%s' 失败: %s", keyword, e)
    return None

  def _find_button_cached_or_ocr(self, keywords: list, img=None) -> tuple | None:
    """
    三级加速定位：缓存坐标（TTL 5min）→ 局部 OCR → 永久兜底 _permanent_fallback (2.2.8)
    """
    _CACHE_TTL = 300  # 5分钟失效，防止直播间切换场景后老坐标漂移
    now = time.time()

    # 第一级：检查短期 TTL 缓存
    for kw in keywords:
      if kw in self._cached_pos:
        entry = self._cached_pos[kw]
        if now - entry.get("ts", 0) < _CACHE_TTL:
          pos = entry.get("pos")
          if isinstance(pos, tuple):
            return pos
        else:
          logger.debug("缓存过期 '%s'，进入 OCR 捕捉环节", kw)
          self._cached_pos.pop(kw, None)

    # 第二级：局部 OCR（只扫底部 1/3）
    if img is None:
      img = self.adb.screenshot()
    for kw in keywords:
      pos = self._find_button_pos(img, kw)
      if pos:
        # OCR 命中！极其珍贵，永久保留。
        self._permanent_fallback[kw] = pos
        return pos

    # 第三级：OCR卡顿、长弹幕遮挡屏幕？直接盲投出终极保险：使用历史中预热获取过的锚点坐标！
    for kw in keywords:
      if kw in self._permanent_fallback:
        pos = self._permanent_fallback[kw]
        logger.warning("🛡️ 触发 OCR 盲区绝地兜底！提取到 [%s] 的极早期永久保存坐标: (%d, %d)", kw, pos[0], pos[1])
        return pos

    return None

  def _verify_sent_text(self, img_before, img_after) -> bool:
    """
    真实验证 2.2.8：完全集成自 CVService 引擎的双图颜色跳变核对模型。
    只要在点击发送后，CV 雷达能在中下部扫到唯一的“微信徽章绿”区域爆发（含有 15~150 px 纯绿面积块跳变），
    无视任何繁杂的文本表情，绝对证实发送成功。
    """
    logger.debug("📸 发送后切入 CVService 进行双图差分比对...")
    success = self._cv_service.verify_sent_diff(img_before, img_after)
    if success:
      logger.info("✅ 真实微标点扫描通过：CVService 探测到了特有绿色块跳变上屏。")
      return True

    # 兜底：如果弹幕滚得太快，隔 0.3s 二次探测
    time.sleep(0.2)
    img_retry = self.adb.screenshot()
    success2 = self._cv_service.verify_sent_diff(img_before, img_retry)
    if success2:
      logger.info("✅ 真实微标点扫描通过：CVService 探测到了特有绿色块跳变上屏（重试探测）。")
      return True

    logger.warning("⚠️ CV 双图差分判定失败：未在跳变区域追踪到专属绿色标记特征！")
    return False

  def _verify_sent_by_danmu_ocr(self, sent_text: str) -> bool:
    """
    iOS 专用验证：通过 OCR 扫描弹幕区域，检查自己发的消息是否出现在弹幕列表里。
    比 CV 绿色标记更可靠，适用于 iOS 视频号没有绿色标记的情况。
    """
    if not sent_text:
      return False

    try:
      # 等待弹幕滚动上来
      time.sleep(0.5)

      # 截图并扫描弹幕区域（屏幕下半部分）
      img = self.adb.screenshot()
      if not img:
        logger.warning("⚠️ iOS OCR 验证：截图失败")
        return False

      # 取弹幕区域 OCR（下半屏，弹幕集中在中下部）
      h, w = img.height, img.width
      danmu_results = self._ocr_service.scan_region(img, y_start_ratio=0.4, conf_threshold=0.25)

      if not danmu_results:
        logger.warning("⚠️ iOS OCR 验证：弹幕区域未识别到任何文字")
        return False

      # 提取所有识别出的文本
      recognized_texts = [text.strip() for (_, text, _) in danmu_results if text.strip()]
      logger.debug("📸 iOS OCR 弹幕区域识别到: %s", recognized_texts[:5])

      # 模糊匹配：检查自己发的消息的关键字是否出现在弹幕列表
      # 取发送内容的前 6 个字符作为关键词（避开可能被 OCR 误识别的部分）
      keywords = sent_text[:min(8, len(sent_text))]
      for recognized in recognized_texts:
        if keywords in recognized or sent_text[:4] in recognized:
          logger.info("✅ iOS OCR 验证成功：检测到发送的消息出现在弹幕区")
          return True

      logger.warning("⚠️ iOS OCR 验证：未在弹幕区找到发送的内容（识别到 %d 条）", len(recognized_texts))
      return False

    except Exception as e:
      logger.warning("⚠️ iOS OCR 验证异常: %s", e)
      return False


  def _try_click_suggestion(self) -> bool:
    """扫描直播间底部的推荐弹幕气泡 → 点击 → 填入文字 → 点击发送 → 验证。"""
    try:
      pil_img = self.adb.screenshot()
      if pil_img is None:
        logger.debug("气泡扫描：截图失败")
        return False
      pos = self._cv_service.find_quick_reply_bubble(pil_img)
      if not pos:
        logger.debug("气泡扫描：未检测到推荐气泡（模板匹配未达阈值）")
        return False

      # 步骤1：点击气泡（把推荐文字填入输入框）
      logger.info("🫧 发现推荐气泡！ -> 坐标 (%d, %d)，点击填入...", pos[0], pos[1])
      self.adb.tap(pos[0], pos[1])
      time.sleep(0.6)

      # 步骤2：OCR 找「发送/发表」按钮
      img_after_bubble = self.adb.screenshot()
      send_keywords = ["发送", "发表"]
      send_pos = self._find_button_cached_or_ocr(send_keywords, img_after_bubble)
      if not send_pos:
        logger.warning("⚠️ 点击气泡后未找到「发送」按钮，可能气泡未生效")
        # 按 BACK 清理残留
        if self.adb.is_physical_device:
          self.adb.press_back()
        return False

      # 步骤3：点击发送
      img_before_send = self.adb.screenshot()
      self.adb.tap(send_pos[0], send_pos[1])
      time.sleep(0.3)

      # 步骤4：CV 验证是否发送成功（绿色标记跳变）
      img_after_send = self.adb.screenshot()
      if self._verify_sent_text(img_before_send, img_after_send):
        logger.info("✅ 推荐气泡发送验证成功！")
        return True
      else:
        logger.warning("⚠️ 推荐气泡发送后 CV 未检测到绿色标记，可能失败")
        return False

    except Exception as e:
      logger.debug("气泡 CV 异常: %s", e)
      return False

  def _do_send(self, reply_text: str) -> bool:
    """
    单次发送尝试 — 三轨路由器

    根据设备类型自动分流到对应的发送策略：
    - iOS:     _send_ios()       — WDA 查找元素 + 系统剪贴板
    - 真机:    _send_physical()  — 三重 BACK 安全门 + 键盘检测
    - 模拟器:  _send_emulator()  — 纯直线流，全程零 BACK
    """
    # 通用步骤: 截图 + OCR 定位「聊一聊」按钮
    img_before = self.adb.screenshot()

    # iOS 路径: 优先用 WDA 元素查找，降级到 OCR
    is_ios = getattr(self.adb, 'device_type', None) == 'ios' or \
             (hasattr(self.adb, '_impl') and hasattr(self.adb._impl, '_client'))

    if is_ios:
      # iOS: 先用 WDA source() 找按钮，比 OCR 快且准
      chat_keywords = ["聊一聊", "说点什么", "参与讨论", "写评论"]
      chat_pos = None
      for kw in chat_keywords:
        elem = self.adb.find_element(kw)
        if elem:
          chat_pos = tuple(int(x) for x in elem.split(","))
          logger.info("🎯 WDA 定位「%s」: %s", kw, chat_pos)
          break
      # 降级: WDA 没找到 → OCR
      if not chat_pos:
        chat_pos = self._find_button_cached_or_ocr(chat_keywords, img_before)
    else:
      chat_keywords = ["聊一聊", "说点什么", "参与讨论", "写评论"]
      chat_pos = self._find_button_cached_or_ocr(chat_keywords, img_before)

    if not chat_pos:
      # 底部 UI 可能被自动隐藏
      logger.info("🔄 底部互动栏未找到，点击屏幕中央唤醒 UI 后重试...")
      h, w = img_before.size[1], img_before.size[0]
      self.adb.tap(w // 2, h // 2)
      time.sleep(1.0)
      img_before = self.adb.screenshot()
      if is_ios:
        for kw in chat_keywords:
          elem = self.adb.find_element(kw)
          if elem:
            chat_pos = tuple(int(x) for x in elem.split(","))
            break
      if not chat_pos:
        chat_pos = self._find_button_cached_or_ocr(chat_keywords, img_before)
    if not chat_pos:
      logger.error("🛑 致命拦截：唤醒重试后仍未找到「聊一聊/说点什么」等互动按钮。")
      logger.error("👉 原因 1：手机可能已锁屏，或按错退出了视频号直播间。")
      logger.error("👉 原因 2：界面被其他弹窗遮挡。为了安全，已放弃本次盲目点击。")
      # iOS fallback: 用固定坐标（底部中间偏左，聊天输入框位置）
      if is_ios and img_before:
        w_fb, h_fb = img_before.size
        chat_pos = (int(w_fb * 0.12), int(h_fb * 0.92))
        logger.info("🔄 iOS fallback: 用固定坐标 (w*0.12, h*0.92) = %s", chat_pos)
      else:
        return False

    # 根据设备类型分流
    if is_ios:
      return self._send_ios(reply_text, img_before, chat_pos)
    elif self.adb.is_physical_device:
      return self._send_physical(reply_text, img_before, chat_pos)
    else:
      return self._send_emulator(reply_text, chat_pos)

  def _send_physical(self, reply_text: str, img_before, chat_pos: tuple) -> bool:
    """
    真机发送策略 — 三重 BACK 安全门

    流程：点击聊一聊 → BACK收键盘(第1道) → 粘贴 → BACK(第2道) → 发送 → BACK(第3道)
    每道 BACK 都通过 dumpsys input_method 检测键盘状态，只在键盘弹出时才按。
    """
    import subprocess as _sp

    def _keyboard_shown() -> bool:
      """检测软键盘是否正在显示"""
      try:
        out = _sp.check_output(
          ['adb', '-s', self.adb.device, 'shell', 'dumpsys', 'input_method'],
          timeout=1.5
        ).decode()
        return "mInputShown=true" in out
      except Exception:
        return False

    def _safe_back(reason: str):
      """仅在键盘确实弹出时才按 BACK"""
      if _keyboard_shown():
        logger.debug("🔽 %s → 检测到键盘弹出，执行 BACK 收起", reason)
        self.adb.press_back()
        time.sleep(0.5)
      else:
        logger.debug("🛡️ %s → 键盘未弹出，跳过 BACK 防止退出直播间", reason)

    # 步骤 1: 点击「聊一聊」
    self.adb.tap(chat_pos[0], chat_pos[1])
    time.sleep(0.6)  # 等待输入框和键盘弹出（从1.0s优化）

    # 步骤 2: 验证输入框是否弹出
    img_after_chat = self.adb.screenshot()
    if not _screen_changed(img_before, img_after_chat):
      logger.warning("⚠️ 点击「聊一聊」后界面无变化，输入框可能未弹出")
      return False

    # 步骤 3: 调用 UIA2 剪贴板粘贴文字（无需关闭键盘，直接注入）
    if not self.adb.input_text(reply_text):
      logger.warning("⚠️ input_text 返回失败")
      return False
    time.sleep(0.3)

    # 【仅此 1 道防遮挡 BACK】粘贴完毕后，收起键盘，确保露出发言/发送按钮供下一阶段 OCR
    _safe_back("防遮挡：粘贴完毕后收键盘")

    # 步骤 4: 点击「发送」按钮
    img_with_input = self.adb.screenshot()
    send_keywords = ["发送", "发表"]
    send_pos = self._find_button_cached_or_ocr(send_keywords, img_with_input)
    if send_pos:
      self.adb.tap(send_pos[0], send_pos[1])
    else:
      logger.error("🛑 致命拦截：输入内容后，未能通过 OCR 找到「发送/发表」按钮。")
      return False

    # 步骤 5: 极速真实验证发送是否成功
    img_after_send = self.adb.screenshot()
    if not self._verify_sent_text(img_with_input, img_after_send):
      logger.warning("⚠️ CV 双核对差分未检测到绿标跳变，发送可能失败。")
      return False

    # 【第3道 BACK】发送后防御性收起残留键盘/输入框
    _safe_back("第3道：发送后防御性收起")

    return True

  def _cleanup_emulator_residue(self):
    """
    模拟器残留状态清理：点击屏幕上半区空白处安全收起残留输入弹窗。
    不能用 BACK（模拟器上 BACK = 退出直播间），用 tap 收起更安全。
    """
    try:
      img = self.adb.screenshot()
      if img:
        w, h = img.size
        # 点击屏幕上半部分 30% 处的中央（远离底部输入框和各种按钮）
        self.adb.tap(w // 2, int(h * 0.3))
        time.sleep(0.5)
        logger.debug("🧹 模拟器残留清理：已点击屏幕空白区域收起输入弹窗")
    except Exception as e:
      logger.debug("模拟器残留清理异常: %s", e)

  def _send_emulator(self, reply_text: str, chat_pos: tuple) -> bool:
    """
    模拟器发送策略 — 纯直线流

    流程：点击聊一聊 → 等待 → 粘贴 → 点击发送 → 验证
    全程零 BACK 操作：模拟器没有软键盘，按 BACK 就是退出直播间。
    """
    # 步骤 1: 点击「聊一聊」
    self.adb.tap(chat_pos[0], chat_pos[1])
    time.sleep(0.8)
    logger.debug("模拟器路线：跳过聊一聊弹出检查，直接进入粘贴步骤")

    # 步骤 2: 调用 UIA2 剪贴板粘贴文字
    if not self.adb.input_text(reply_text):
      logger.warning("⚠️ input_text 返回失败")
      return False
    time.sleep(0.3)

    # 步骤 3: 点击「发送」按钮
    img_with_input = self.adb.screenshot()
    send_keywords = ["发送", "发表"]
    send_pos = self._find_button_cached_or_ocr(send_keywords, img_with_input)
    if send_pos:
      self.adb.tap(send_pos[0], send_pos[1])
    else:
      logger.error("🛑 致命拦截：输入内容后，未能通过 OCR 找到「发送/发表」按钮。")
      return False

    # 步骤 4: 极速真实验证发送是否成功
    img_after_send = self.adb.screenshot()
    if not self._verify_sent_text(img_with_input, img_after_send):
      logger.warning("⚠️ 模拟器 CV 双核对差分未检测到绿标跳变，发送可能失败。")
      self._cleanup_emulator_residue()
      return False

    return True

  def _send_ios(self, reply_text: str, img_before, chat_pos: tuple) -> bool:
    """
    iOS 发送策略 — WDA 驱动

    流程：WDA 点击「聊一聊」→ 剪贴板粘贴 → WDA/OCR 找「发送」→ 点击 → 验证
    注意事项：
    - iOS 没有 UIA2，用 WDA 的 name 查找或 OCR 定位
    - 没有 BACK 键，用左边缘滑动代替
    - 键盘无法通过 dumpsys 检测，用截图差分判断
    """
    # 步骤 1: 点击「聊一聊」
    self.adb.tap(chat_pos[0], chat_pos[1])
    time.sleep(0.8)

    # 步骤 2: 验证输入框是否弹出（截图差分）
    img_after_chat = self.adb.screenshot()
    if not _screen_changed(img_before, img_after_chat):
      logger.warning("⚠️ iOS: 点击「聊一聊」后界面无变化")
      return False

    # 步骤 3: 输入文字 — 用系统剪贴板中转（中文必须走剪贴板）
    if not self.adb.input_text(reply_text):
      logger.warning("⚠️ iOS: input_text 返回失败")
      return False
    time.sleep(0.5)

    # 步骤 4: 收起键盘 — iOS 按键盘上的「完成」或点击屏幕空白处
    # 尝试找键盘上的「完成」按钮
    if not self.adb.find_and_click("完成"):
      # 找不到就点屏幕上方空白处收起键盘
      img = self.adb.screenshot()
      if img:
        w, h = img.size
        self.adb.tap(w // 2, int(h * 0.25))
    time.sleep(0.5)

    # 步骤 5: 点击「发送」按钮 — 先 WDA 查找，降级 OCR
    send_pos = None
    for kw in ["发送", "发表"]:
      elem = self.adb.find_element(kw)
      if elem:
        send_pos = tuple(int(x) for x in elem.split(","))
        break
    if not send_pos:
      img_with_input = self.adb.screenshot()
      send_pos = self._find_button_cached_or_ocr(["发送", "发表"], img_with_input)

    if send_pos:
      self.adb.tap(send_pos[0], send_pos[1])
    else:
      logger.error("🛑 iOS: 未找到「发送/发表」按钮")
      # 降级: 尝试按 Enter 键发送
      self.adb.press_enter()

    time.sleep(0.5)

    # 步骤 7: 收起输入框 — 点击屏幕中央空白处（避开顶部按钮和底部输入框）
    img_tmp = self.adb.screenshot()
    if img_tmp:
      w_tmp, h_tmp = img_tmp.size
      self.adb.tap(w_tmp // 2, int(h_tmp * 0.5))  # 点击屏幕中央
    time.sleep(0.3)

    # 步骤 8: 验证发送成功 — iOS 用 OCR 弹幕验证（无绿色标记）
    if not self._verify_sent_by_danmu_ocr(reply_text):
      logger.warning("⚠️ iOS: OCR 未在弹幕区检测到发送的消息")
      return False

    return True

  def send_reply(self, reply_text: str, sales_stage: str = "默认阶段") -> bool:
    """通过 ADB 在直播间发送弹幕（带验证 + 重试 + 并发锁 + 防封限流）"""
    if not reply_text:
      return False

    # ===== 防封：每日消息上限检查 =====
    today = date.today()
    if self._daily_date != today:
      # 跨天重置计数
      self._daily_count = 0
      self._daily_date = today
    if self._daily_count >= self.DAILY_SEND_LIMIT:
      logger.warning("🛑 今日已发送 %d 条，达到每日上限 %d，停止发送",
                     self._daily_count, self.DAILY_SEND_LIMIT)
      return False

    # ===== 防封：连续发送冷却递增 =====
    # 空闲超过 15 分钟，重置连续计数
    if time.time() - self._last_consecutive_reset > 900:
      self._consecutive_sends = 0
      self._last_consecutive_reset = time.time()

    # 获取当前阶段的基准冷却时间，未配置则使用默认值
    base_cooldown = _STAGE_COOLDOWN_MAP.get(sales_stage, self.config.REPLY_COOLDOWN)

    # 连续发送超过阈值后冷却翻倍（模拟真人不可能持续密集互动）
    if self._consecutive_sends >= self.CONSECUTIVE_THRESHOLD:
      base_cooldown *= 2
      logger.debug("防封：连续发送 %d 条，冷却翻倍至 %ds",
                   self._consecutive_sends, base_cooldown)
    
    # 策略1：注入 ±30% 的随机抖动延迟，使得发送节点拟人化（避免总是整10秒钟发）
    if self._strategy_switches.get('jitter_delay', True):
      jitter = base_cooldown * random.uniform(-0.3, 0.3)
    else:
      jitter = 0
    current_cooldown = base_cooldown + jitter

    # 非阻塞地检查冷却，避免排队时无效占用别的发短信时间
    elapsed = time.time() - self._last_reply_time
    if elapsed < current_cooldown:
      logger.debug("冷却中，跳过（阶段 %s: %.1fs / %ss）", sales_stage, elapsed, current_cooldown)
      return False

    # 加锁：同一时刻只允许一个线程进行 ADB 发送操作
    with self._send_lock:
      # 获取到锁后，可能已经过了段时间，还要再 check 一遍冷却时间（Double-check Locking 原理）
      elapsed = time.time() - self._last_reply_time
      if elapsed < current_cooldown:
        logger.debug("等待锁期间进入冷却，放弃发送（阶段 %s）", sales_stage)
        return False

      # 指令直通标记：命中 cmd_echo 的结果需要绕过沉默和去重
      is_cmd = getattr(self, '_last_cmd_echo', False)
      self._last_cmd_echo = False  # 立即重置，防止后续非指令消息误用

      # 指令直通独立限流：连续指令超过阈值后降级为普通消息
      if is_cmd:
        now_cmd = time.time()
        if now_cmd - self._cmd_echo_last_time > self.CMD_ECHO_COOLDOWN:
          self._cmd_echo_count = 0  # 超过冷却周期，重置计数
        self._cmd_echo_count += 1
        self._cmd_echo_last_time = now_cmd
        if self._cmd_echo_count > self.CMD_ECHO_BURST_LIMIT:
          logger.warning("🚦 指令限流：连续 %d 次指令直通，降级为普通消息（恢复沉默/去重检查）",
                         self._cmd_echo_count)
          is_cmd = False  # 降级：恢复沉默概率和去重检查

      # 策略2：沉默概率计算。指令直通结果不参与沉默跳过（主播喊扣1时真人100%执行）
      if self._strategy_switches.get('silence_skip', True) and not is_cmd:
        skip_prob = _STAGE_SKIP_PROB.get(sales_stage, 0.2)
        if random.random() < skip_prob:
          logger.info("👻 真人行为模拟：本轮沉默跳过发弹幕 (跳过概率: %.0f%%)", skip_prob * 100)
          # 即使跳过了也得重置冷却，否则下次识别又会马上触发导致密集发，模拟"看了一会不带节奏"
          self._last_reply_time = time.time()
          return False
        
      # 策略3：强去重记忆拦截。指令直通结果不参与去重（连续扣1是正常行为）
      if self._strategy_switches.get('dedup_memory', True) and not is_cmd:
        if self._is_too_similar(reply_text):
          logger.warning("♻️ 拦截极度相似弹幕: %s", reply_text)
          # 不重置冷却，让下一次有效的话题尽早发出来
          return False

      logger.info("发送弹幕: %s", reply_text)
      # v3.0.0: 在发送前就记录时间，让发送耗时算入冷却期
      # 这样冷却时间是"两次发送的间隔"而非"发送后等待"
      self._last_reply_time = time.time()

      # 最多尝试 2 次（初次 + 1 次重试）
      is_ios = getattr(self.adb, 'device_type', None) == 'ios' or \
               (hasattr(self.adb, '_impl') and hasattr(self.adb._impl, '_client'))
      for attempt in range(2):
        if attempt > 0:
          logger.info("重试发送（第 %d 次）...", attempt)
          if is_ios:
            # iOS: 点屏幕空白处收起残留输入框
            img = self.adb.screenshot()
            if img:
              w, h = img.size
              self.adb.tap(w // 2, int(h * 0.25))
          elif self.adb.is_physical_device:
            try:
              import subprocess as _sp
              _ime = _sp.check_output(['adb', '-s', self.adb.device, 'shell', 'dumpsys', 'input_method'], timeout=1.5).decode()
              if "mInputShown=true" in _ime:
                self.adb.press_back()
              else:
                logger.warning("🛡️ 重试前拦截盲退：键盘未弹出，跳过 BACK")
            except Exception:
              pass
          else:
            self._cleanup_emulator_residue()
          time.sleep(0.5)

        try:
          if self._do_send(reply_text):
            # 发送成功计入历史记忆，供往后去重比对（时间已在发送前记录）
            self._sent_history.append(reply_text)
            # 防封：更新计数器
            self._daily_count += 1
            self._consecutive_sends += 1
            self._last_consecutive_reset = time.time()
            logger.info("✅ 弹幕发送成功（已验证）[今日第 %d/%d 条]",
                        self._daily_count, self.DAILY_SEND_LIMIT)
            # 85% 概率额外点击一个官方推荐气泡（模拟真人浏览习惯）
            if random.random() < 0.85:
              time.sleep(random.uniform(0.5, 1.0))  # 缩短气泡延迟
              try:
                self._try_click_suggestion()
              except Exception as e:
                logger.debug("气泡点击异常（不影响发送）: %s", e)
            return True
        except Exception as e:
          logger.error("发送异常: %s", str(e)[:120])

      # 所有尝试均失败
      logger.error("❌ 弹幕发送失败（已重试），放弃: %s", reply_text[:20])
      # 清理残留
      if is_ios:
        img = self.adb.screenshot()
        if img:
          self.adb.tap(img.size[0] // 2, int(img.size[1] * 0.25))
      elif self.adb.is_physical_device:
        try:
          import subprocess as _sp
          _ime = _sp.check_output(['adb', '-s', self.adb.device, 'shell', 'dumpsys', 'input_method'], timeout=1.5).decode()
          if "mInputShown=true" in _ime:
            self.adb.press_back()
        except Exception:
          pass
      else:
        self._cleanup_emulator_residue()
      return False


if __name__ == '__main__':
  # 使用 from_env() 确保加载 .env 配置
  app_cfg = AppConfig.from_env()
  resp = Responder(app_config=app_cfg)
  test_reply = resp.generate_reply(
    "TestUser", "怎么卖？",
    sales_stage="CALL_TO_ACTION", product_info="iPhone 15 Pro"
  )
  print(f"回复: {test_reply}")
  # result = resp.send_reply(test_reply, sales_stage="CALL_TO_ACTION")
  # print(f"发送结果: {result}")

