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
from collections import deque
from datetime import date

import easyocr
import numpy as np
from openai import OpenAI

from config.settings import AppConfig
from core.adb_controller import ADBController
from utils.logger import setup_logger

logger = setup_logger(__name__)

# 截图比较时取屏幕底部 1/5 区域，键盘弹出/消失会导致该区域大幅变化
_BOTTOM_RATIO = 0.2
# 像素变化阈值：底部区域平均像素差 > 此值 → 认为界面发生了变化
_PIXEL_DIFF_THRESHOLD = 15

# 针对 12 个销售阶段配置不同的弹幕冷却时间（秒）
# key 与 SalesStage 枚举名对齐，作为「一个真实粉丝」的合理发言间隔，避免过快被判定为水军
_STAGE_COOLDOWN_MAP = {
    "HOOK_RETENTION": 8,        # 悬念留人（不怎么说话）
    "ENGAGEMENT_TAGGING": 8,    # 互动打标签
    "PAIN_POINT": 8,            # 痛点挖掘
    "SOLUTION_ITCH": 6,         # 提供方案
    "CORE_ENDORSEMENT": 6,      # 核心卖点
    "VISUAL_PROOF": 6,          # 场景验货
    "PRICE_ANCHOR": 5,          # 竞品对比
    "PRICE_REVEAL": 5,          # 破底价
    "BONUS_STACKING": 5,        # 赠品叠加
    "URGENCY_SCARCITY": 4,      # 限时限量（开始活跃）
    "CALL_TO_ACTION": 4,        # 逼单倒数（最活跃）
    "RISK_REVERSAL": 5,         # 售后兜底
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

  def __init__(self, app_config: AppConfig = None, adb=None, ocr_reader=None):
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

    # OCR reader（优先使用外部传入的共享实例）
    self._ocr = ocr_reader

    # 坐标缓存：记住上次 OCR 成功定位到的按钮坐标，下次直接复用谱过 OCR
    # 格式: {"key": {"pos": (x, y), "ts": time.time()}}
    # 缓存 TTL: 5分钟，超过后强制重新 OCR（防止直播间切换场景后坐标漂移）
    self._cached_pos: dict[str, dict] = {}
    # UIA2 盲区标记：微信直播间的 UI 树是空的，首次确认后直接跳过 UIA2 省 3-5s
    self._uia2_blind = False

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

    # [关键优化] 提前在后台线程预热 EasyOCR（避免懒加载时 ~65s 阻塞导致 UIA2 session 超时失效）
    # 外部传入了 ocr_reader 则直接复用，不重复加载
    if self._ocr is None:
      import threading as _threading
      def _warmup():
        logger.info("后台预热 EasyOCR 模型（避免首次发送时阻塞）...")
        self._ocr = easyocr.Reader(['ch_sim'], gpu=False, verbose=False)
        logger.info("EasyOCR 预热完成，首次发送将零延迟加载")
      _threading.Thread(target=_warmup, daemon=True, name="EasyOCR-Warmup").start()


  def _get_llm_client(self):
    """延迟并动态实例化 OpenAI 客户端，当 API Key 改变时自动重建"""
    current_key = self.config.LLM_API_KEY
    if not current_key or current_key == "your_api_key_here":
      return None

    if self._client is None or self._cached_api_key != current_key:
      logger.info("动态初始化或重建 LLM 客户端: [%s]", self.config.LLM_MODEL)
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
        # 只取最后一句进行指令匹配，避免旧上下文中的指令误命中
        last_sentence = message.strip().rsplit(' ', 1)[-1] if ' ' in message else message
        _CN_DIGIT_MAP = str.maketrans('一二三四五六七八九十', '1234567890')

        # 模式1：「扣/打/刷/加」+ 可选间隔词 + 数字
        #   匹配：扣1、扣个1、打个1、刷1、刷一波666、公屏扣个1
        m1 = re.search(r'[扣打刷加][个了一下波\s]*([一二三四五六七八九十\d]+)', last_sentence)
        # 模式2：反向语序「把X扣/打/刷在」
        #   匹配：把1扣在公屏上、把一打在屏幕上
        m2 = re.search(r'把\s*([一二三四五六七八九十\d]+)\s*[扣打刷]', last_sentence)
        # 模式3：「来个/来波/整个」+ 数字
        #   匹配：来个666、来波1、整个1
        m3 = re.search(r'[来整][个波一]\s*([一二三四五六七八九十\d]+)', last_sentence)
        # 模式4：文字指令「扣+关键词」
        #   匹配：扣已拍、扣想要、扣需要、扣已关注
        m4 = re.search(r'扣[个了一下\s]*(已拍|想要|需要|已关注|有|要|买了|抢到了|收到了)', last_sentence)
        # 模式5：「X扣起来/刷起来/打起来」（无指定数字，默认1）
        #   匹配：扣起来、1刷起来、小1扣起来不要停
        m5 = re.search(r'([一二三四五六七八九十\d]*)\s*[扣刷打]起来', last_sentence)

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
        # 构建真实消费者视角的 System Prompt（融入6大消费者弹幕行为类型）
        # 策略4/5b 动态影响 Prompt
        emotion_rule = (f"4. 情绪跟随：感知主播话语中的情绪（激动/平缓/搞笑），你的回复必须同步相应的情绪浓度。\n" 
                        if self._strategy_switches.get('emotion_follow', True) else "")
        screen_rule = (f"5. 屏幕感知限制：你是隔着手机屏幕看直播的，闻不到气味、摸不到质感、尝不到味道。\n"
                       f"   所以不能说'好香啊''好滑''好甜'这种需要亲身体验的话。\n"
                       f"   要用间接表达：'看着就好香的样子''感觉应该很甜吧''香不香呀想种一盆'。\n"
                       if self._strategy_switches.get('screen_aware', True) else "")

        context_prompt = (
            f"{self.persona}\n\n"
            f"【直播间当前状态】\n"
            f"- 销售阶段: {sales_stage}\n"
            f"- 商品信息: {product_info}\n"
            f"【核心要求】\n"
            f"1. 跟随指令：主播说'扣1''打1''想要的扣XX'时，直接回'1'或对应内容，不要多说。\n"
            f"2. 贴合商品：从主播话里判断卖什么（水果/花卉/护肤品/服装等），回复要具体。\n"
            f"   例：卖水果→'看着好甜的样子'；卖花→'好漂亮想养一盆'；卖衣服→'这颜色我喜欢'。\n"
            f"3. 禁止场控话术：禁止说'冲''抢''手慢无''左下角''上车''拍了拍了'等煽动性用语。\n"
            f"{emotion_rule}"
            f"{screen_rule}"
            f"6. 自然多样：随机使用以下消费者行为之一：\n"
            f"   - 好奇提问（'这个能放多久呀''适合油皮吗'）\n"
            f"   - 真实感受（'看着好诱人啊''这颜色也太美了'）\n"
            f"   - 犹豫纠结（'想买又怕踩雷''买大的还是小的好'）\n"
            f"   - 体验分享（'我之前买过类似的挺好用''上次买的还没吃完呢'）\n"
            f"   - 关心细节（'能保存多久''会不会掉色''包不包邮'）\n"
            f"   - 简短赞叹（'哇好香啊''这也太好看了吧'）\n"
        )

        response = client.chat.completions.create(
          model=self.config.LLM_MODEL,
          messages=[
            {"role": "system", "content": context_prompt},
            {"role": "user",
             "content": f"主播刚才说：{message}\n你作为消费者自然回一句弹幕（15字内，贴合商品，像真人打字）："}
          ],
          max_tokens=30,
          temperature=0.85
        )
        reply = response.choices[0].message.content.strip()
        # 去掉可能的引号包裹
        reply = reply.strip('"\'""\u2018\u2019')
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
        
    mutations = [
        lambda t: t.rstrip('。！？~，'),           # 去标点
        lambda t: t + random.choice(['啊','呀','哦','嘞','噢','哈']),  # 加语气词
        lambda t: t[0] + t if len(t) > 2 and random.random() > 0.5 else t,  # 首字重复（如好好看）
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

  def _ensure_ocr(self):
    """惰性初始化 OCR reader（首次调用时才加载模型）"""
    if self._ocr is None:
      logger.info("初始化 EasyOCR（仅首次）...")
      self._ocr = easyocr.Reader(['ch_sim'], gpu=False, verbose=False)
    return self._ocr

  def _find_button_pos(self, img, keyword: str) -> tuple | None:
    """
    用 OCR 在截图上定位按钮文字的中心坐标
    
    优化策略：只裁剪屏幕底部 1/3 区域进行 OCR 推理
    按钮（聊一聊/发送）永远在屏幕下半部分，裁剪后推理面积减少 ~66%，速度提升 2-3 倍
    返回的坐标已换算回全屏绝对坐标
    """
    if img is None:
      return None
    try:
      reader = self._ensure_ocr()
      arr = np.array(img)
      h, w = arr.shape[:2]
      # 只取底部 1/2 进行 OCR，适配不同屏占比的实机
      crop_y = int(h * 0.5)
      cropped = arr[crop_y:, :, :]

      # 高分辨率缩放：超过 800px 宽时缩到 720px，EasyOCR 对小字识别率大幅提升
      # 坐标会在后面按 scale_factor 换算回原始分辨率
      scale_factor = 1.0
      if w > 800:
        from PIL import Image as _PILImage
        target_w = 720
        scale_factor = w / target_w
        crop_h = cropped.shape[0]
        target_h = int(crop_h / scale_factor)
        cropped_pil = _PILImage.fromarray(cropped)
        cropped_pil = cropped_pil.resize((target_w, target_h), _PILImage.LANCZOS)
        cropped = np.array(cropped_pil)
        logger.debug("高分辨率缩放: %dx%d → %dx%d (scale=%.2f)", w, crop_h, target_w, target_h, scale_factor)

      results = reader.readtext(cropped)
      for (bbox, text, conf) in results:
        if conf < 0.3:
          continue
        if keyword in text.strip():
          xs = [p[0] for p in bbox]
          ys = [p[1] for p in bbox]
          cx = int((min(xs) + max(xs)) / 2 * scale_factor)
          cy = int((min(ys) + max(ys)) / 2 * scale_factor) + crop_y
          logger.debug("OCR 定位 '%s' → (%d, %d) [裁剪区域]", keyword, cx, cy)
          # 缓存成功坐标，带时间戳实现 TTL 期限
          self._cached_pos[keyword] = {"pos": (cx, cy), "ts": time.time()}
          return (cx, cy)
    except Exception as e:
      logger.debug("OCR 定位 '%s' 失败: %s", keyword, e)
    return None

  def _find_button_cached_or_ocr(self, keywords: list, img=None) -> tuple | None:
    """
    三级加速定位：缓存坐标（TTL 5min）→ 局部 OCR → None
    绝大多数时候直接命中缓存（0ms），只有首次或 TTL 到期时才跑 OCR
    """
    _CACHE_TTL = 300  # 5分钟失效，防止直播间切换场景后老坐标漂移
    now = time.time()

    # 第一级：缓存命中（瞬间返回）
    for kw in keywords:
      if kw in self._cached_pos:
        entry = self._cached_pos[kw]
        if now - entry["ts"] < _CACHE_TTL:
          pos = entry["pos"]
          logger.debug("缓存命中 '%s' → (%d, %d) [TTL剩余: %.0fs]", kw, pos[0], pos[1], _CACHE_TTL - (now - entry["ts"]))
          return pos
        else:
          logger.debug("缓存过期 '%s'，重新 OCR", kw)
          del self._cached_pos[kw]

    # 第二级：局部 OCR（只扫底部 1/3）
    if img is None:
      img = self.adb.screenshot()
    for kw in keywords:
      pos = self._find_button_pos(img, kw)
      if pos:
        return pos

    return None

  def _verify_sent_text(self, img, target_text: str) -> bool:
    """
    真实文本验证：在屏幕中下部扫描弹幕列表，确认发送的文本已上屏。
    支持短暂重试：首次截图未命中时，间隔 0.3s 再截一次重试，
    防止万人直播间弹幕滚动极快导致自己的消息被刷走。
    """
    def _ocr_match_once(scan_img) -> bool:
      """对单张截图执行一次 OCR 匹配"""
      if scan_img is None:
        return False
      arr = np.array(scan_img)
      h, w = arr.shape[:2]
      crop_y_start = int(h * 0.4)
      crop_y_end = int(h * 0.9)
      cropped = arr[crop_y_start:crop_y_end, :, :]

      # 高分辨率缩放：与 _find_button_pos 同策略，提升 OCR 识别率
      if w > 800:
        from PIL import Image as _PILImage
        target_w = 720
        crop_h = cropped.shape[0]
        target_h = int(crop_h * target_w / w)
        cropped_pil = _PILImage.fromarray(cropped)
        cropped_pil = cropped_pil.resize((target_w, target_h), _PILImage.LANCZOS)
        cropped = np.array(cropped_pil)

      results = reader.readtext(cropped)

      for (bbox, text, conf) in results:
        if conf < 0.3:
          continue
        clean_t = clean(text)
        # 匹配优先级1: 包含"我"且包含目标内容
        if "我" in clean_t and clean_target in clean_t:
          logger.info("✅ 真实验证：识别到带有「我」字的弹幕成功上屏 (识别原文: %s)", text)
          return True
        # 匹配优先级2: 包含配置的昵称且包含目标内容
        if clean_nick and clean_nick in clean_t and clean_target in clean_t:
          logger.info("✅ 真实验证：识别到带有配置昵称的弹幕成功上屏 (识别原文: %s)", text)
          return True
        # 匹配优先级3: 长文本包含匹配
        if len(clean_target) > 2 and clean_target in clean_t:
          logger.info("✅ 真实验证：长文本高度吻合成功上屏 (识别原文: %s)", text)
          return True
        # 匹配优先级4: 短文本精确匹配
        if len(clean_target) <= 2 and clean_target == clean_t:
          logger.info("✅ 真实验证：短文本精确独立吻合成功上屏 (识别原文: %s)", text)
          return True
      return False

    try:
      reader = self._ensure_ocr()
      clean = lambda t: re.sub(r'[^\w\u4e00-\u9fa5]', '', t)
      clean_target = clean(target_text)
      if not clean_target:
        return True  # 全是标点符号等视为放行
      bot_nickname = getattr(self.config, 'BOT_NICKNAME', '')
      clean_nick = clean(bot_nickname) if bot_nickname else ''

      # 第一次：用调用方传入的截图
      if _ocr_match_once(img):
        return True

      # 第二次：间隔 0.3s 重新截图再试一次（弹幕可能还在滚动中）
      time.sleep(0.3)
      img_retry = self.adb.screenshot()
      if _ocr_match_once(img_retry):
        return True

      logger.warning("⚠️ OCR 回查（含重试）未在屏幕中捕捉到: '%s'", target_text)
      return False
    except Exception as e:
      logger.error("OCR 验证异常: %s", e)
      return False


  def _try_click_suggestion(self) -> bool:
    """
    扫描直播间底部的推荐弹幕气泡并随机点击一个。
    
    微信视频号直播间在弹幕区域上方会展示 2~4 个推荐弹幕气泡（如 "来了" "好看" "666"），
    点击后直接发送（不需要再手工输入+点发送按钮），行为非常像真人。
    
    实现方式：截图 → OCR 扫描底部 1/2 区域 → 寻找多个短文本候选 → 随机点击一个
    """
    try:
      img = self.adb.screenshot()
      if img is None:
        return False
      
      reader = self._ensure_ocr()
      arr = np.array(img)
      h, w = arr.shape[:2]
      
      # 推荐气泡一般出现在屏幕底部 1/2 区域、弹幕列表的下方
      crop_y = int(h * 0.5)
      cropped = arr[crop_y:, :, :]
      
      results = reader.readtext(cropped)
      
      # 寻找气泡候选：短文本（2~8字）、置信度较高、排除已知按钮文字
      excluded = {"聊一聊", "说点什么", "参与讨论", "写评论", "发送", "发表", "关注", "分享", "礼物"}
      candidates = []
      for (bbox, text, conf) in results:
        text_clean = text.strip()
        if conf < 0.5 or len(text_clean) < 1 or len(text_clean) > 8:
          continue
        if text_clean in excluded:
          continue
        # 计算文本中心坐标（换算回全屏坐标）
        xs = [p[0] for p in bbox]
        ys = [p[1] for p in bbox]
        cx = int((min(xs) + max(xs)) / 2)
        cy = int((min(ys) + max(ys)) / 2) + crop_y
        candidates.append((text_clean, cx, cy, conf))
      
      if not candidates:
        logger.debug("未找到推荐弹幕气泡")
        return False
      
      # 随机选一个气泡点击
      chosen = random.choice(candidates)
      text, cx, cy, conf = chosen
      logger.info("🫧 点击推荐弹幕气泡: '%s' → (%d, %d) [置信度: %.2f]", text, cx, cy, conf)
      self.adb.tap(cx, cy)
      
      # 记录到发送历史（供去重用）
      self._sent_history.append(text)
      
      # 等待发送动画
      time.sleep(1.0)
      return True
    except Exception as e:
      logger.debug("推荐气泡点击失败: %s", e)
      return False

  def _do_send(self, reply_text: str) -> bool:
    """
    单次发送尝试 — 双轨路由器

    根据设备类型自动分流到对应的发送策略：
    - 真机: _send_physical()  — 三重 BACK 安全门 + 键盘检测
    - 模拟器: _send_emulator() — 纯直线流，全程零 BACK
    """
    # 通用步骤: 截图 + OCR 定位「聊一聊」按钮
    img_before = self.adb.screenshot()
    chat_keywords = ["聊一聊", "说点什么", "参与讨论", "写评论"]
    chat_pos = self._find_button_cached_or_ocr(chat_keywords, img_before)
    if not chat_pos:
      # 底部 UI 可能被自动隐藏（微信直播间不操作一段时间后会收起弹幕栏）
      # 点击屏幕中央唤醒 UI，等 1.5s 后重试 OCR
      logger.info("🔄 底部互动栏未找到，点击屏幕中央唤醒 UI 后重试...")
      h, w = img_before.size[1], img_before.size[0]
      self.adb.tap(w // 2, h // 2)
      time.sleep(1.5)
      img_before = self.adb.screenshot()
      chat_pos = self._find_button_cached_or_ocr(chat_keywords, img_before)
    if not chat_pos:
      logger.error("🛑 致命拦截：唤醒重试后仍未找到「聊一聊/说点什么」等互动按钮。")
      logger.error("👉 原因 1：手机可能已锁屏，或按错退出了视频号直播间。")
      logger.error("👉 原因 2：界面被其他弹窗遮挡。为了安全，已放弃本次盲目点击。")
      return False

    # 根据设备类型分流
    if self.adb.is_physical_device:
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
        time.sleep(0.8)
      else:
        logger.debug("🛡️ %s → 键盘未弹出，跳过 BACK 防止退出直播间", reason)

    # 步骤 1: 点击「聊一聊」
    self.adb.tap(chat_pos[0], chat_pos[1])

    # 【第1道 BACK】等键盘完全弹出后收起，保留底部输入框
    time.sleep(1.5)
    _safe_back("第1道：点击聊一聊后收键盘")

    # 二次确认：BACK 是否把输入框也关掉了
    img_after_back = self.adb.screenshot()
    if not _screen_changed(img_before, img_after_back):
      logger.warning("⚠️ press_back 后底部输入框消失，重新点击「聊一聊」")
      self.adb.tap(chat_pos[0], chat_pos[1])
      time.sleep(1.5)
      _safe_back("第1道重试：重新点击后收键盘")

    # 步骤 2: 验证输入框是否在底部保留
    img_after_chat = self.adb.screenshot()
    if not _screen_changed(img_before, img_after_chat):
      logger.warning("⚠️ 点击「聊一聊」后界面无变化，输入框可能未弹出")
      return False

    # 步骤 3: 调用 UIA2 剪贴板粘贴文字
    if not self.adb.input_text(reply_text):
      logger.warning("⚠️ input_text 返回失败")
      return False
    time.sleep(0.8)

    # 【第2道 BACK】粘贴后检测键盘是否又弹起（PASTE 事件容易唤醒键盘）
    _safe_back("第2道：粘贴后检测键盘")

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
    if not self._verify_sent_text(img_after_send, reply_text):
      logger.warning("⚠️ 发送验证失败：OCR 未在屏幕上捕捉到目标文本（%s）。", reply_text[:10])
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
    time.sleep(1.5)
    logger.debug("模拟器路线：跳过聊一聊弹出检查，直接进入粘贴步骤")

    # 步骤 2: 调用 UIA2 剪贴板粘贴文字
    if not self.adb.input_text(reply_text):
      logger.warning("⚠️ input_text 返回失败")
      return False
    time.sleep(0.8)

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
    if not self._verify_sent_text(img_after_send, reply_text):
      logger.warning("⚠️ 发送验证失败：OCR 未在屏幕上捕捉到目标文本（%s）。", reply_text[:10])
      self._cleanup_emulator_residue()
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
      
      # 最多尝试 2 次（初次 + 1 次重试）
      for attempt in range(2):
        if attempt > 0:
          logger.info("重试发送（第 %d 次）...", attempt)
          # 真机：仅在键盘弹出时按 BACK；模拟器：tap 空白区清理残留
          if self.adb.is_physical_device:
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
          time.sleep(0.8)

        try:
          if self._do_send(reply_text):
            self._last_reply_time = time.time()
            # 发送成功计入历史记忆，供往后去重比对
            self._sent_history.append(reply_text)
            # 防封：更新计数器
            self._daily_count += 1
            self._consecutive_sends += 1
            self._last_consecutive_reset = time.time()
            logger.info("✅ 弹幕发送成功（已验证）[今日第 %d/%d 条]",
                        self._daily_count, self.DAILY_SEND_LIMIT)
            # 85% 概率额外点击一个官方推荐气泡（模拟真人浏览习惯）
            if random.random() < 0.85:
              time.sleep(random.uniform(2.0, 5.0))  # 真人不会发完马上点气泡
              try:
                self._try_click_suggestion()
              except Exception as e:
                logger.debug("气泡点击异常（不影响发送）: %s", e)
            return True
        except Exception as e:
          logger.error("发送异常: %s", str(e)[:120])

      # 所有尝试均失败
      logger.error("❌ 弹幕发送失败（已重试），放弃: %s", reply_text[:20])
      # 真机上仅在键盘弹出时才按 BACK；模拟器上用 tap 空白区清理残留
      if self.adb.is_physical_device:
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

