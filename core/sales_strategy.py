"""
sales_strategy.py — 12阶段销售漏斗与状态机引擎
"""
import queue
import time
import logging
import re
from collections import deque
from enum import Enum, auto
from openai import OpenAI

from utils.logger import setup_logger
from config.settings import AppConfig

logger = setup_logger(__name__)

class SalesStage(Enum):
    UNKNOWN = auto()
    HOOK_RETENTION = auto()      # 1. 悬念留人
    ENGAGEMENT_TAGGING = auto()  # 2. 互动打标签
    PAIN_POINT = auto()          # 3. 痛点挖掘
    SOLUTION_ITCH = auto()       # 4. 提供方案/痒点爽点
    CORE_ENDORSEMENT = auto()    # 5. 核心卖点与强背书
    VISUAL_PROOF = auto()        # 6. 场景验货视觉冲击
    PRICE_ANCHOR = auto()        # 7. 竞品对比与高昂价格锚点
    PRICE_REVEAL = auto()        # 8. 破底价揭秘
    BONUS_STACKING = auto()      # 9. 赠品叠加
    URGENCY_SCARCITY = auto()    # 10. 限时限量制造恐慌
    CALL_TO_ACTION = auto()      # 11. 终极逼单倒数上车
    RISK_REVERSAL = auto()       # 12. 无风险售后兜底

class SalesStrategy:
    """
    负责维护 12 个销售阶段的状态机引擎。
    基于上下文缓冲使用 LLM(优先) 或 正则表达式(兜底) 分类。
    """
    def __init__(self, silence_timeout: int = 60, app_config: AppConfig = None):
        if app_config is None:
            app_config = AppConfig.from_env()
            
        self.app_config = app_config
        self.current_stage = SalesStage.HOOK_RETENTION
        self._last_llm_call_time = 0.0  # LLM 去抖：上次调用时间
        self.silence_timeout = silence_timeout
        self.last_speech_time = time.time()
        self.on_stage_change = None
        
        self.context_buffer = deque(maxlen=5)
        
        self.client = None
        if self.app_config.LLM_API_KEY:
            logger.info("初始化 AI 客户端 (base_url=%s, model=%s)", 
                       self.app_config.LLM_API_BASE, self.app_config.LLM_MODEL)
            self.client = OpenAI(
                api_key=self.app_config.LLM_API_KEY,
                base_url=self.app_config.LLM_API_BASE
            )

        self.fallback_patterns = {
            SalesStage.HOOK_RETENTION: re.compile(r"别走|不要划走|停|漏|天大|福利|送|发财|留步", re.IGNORECASE),
            SalesStage.ENGAGEMENT_TAGGING: re.compile(r"扣|打在公屏上|灯牌|关注不迷路|点点赞|赞|刷波|想要", re.IGNORECASE),
            SalesStage.PAIN_POINT: re.compile(r"是不是|烦恼|很差|糟糕|垮|黄|干|粗|胖|脱发|过敏|困扰", re.IGNORECASE),
            SalesStage.SOLUTION_ITCH: re.compile(r"想象|多好|瞬间|立竿见影|救星|法宝|解决|神器", re.IGNORECASE),
            SalesStage.CORE_ENDORSEMENT: re.compile(r"同款|销量|破.*单|专柜|明星|材质|成分|专利|独家|背书", re.IGNORECASE),
            SalesStage.VISUAL_PROOF: re.compile(r"眼见为实|你看|倒水|测试|拉伸|防水|对比|左脸|右脸|上脸", re.IGNORECASE),
            SalesStage.PRICE_ANCHOR: re.compile(r"商场|平时|原价|日常卖|起步价|别人家|专柜价|多少钱", re.IGNORECASE),
            SalesStage.PRICE_REVEAL: re.compile(r"不要.*不要.*只要|跌破|底价|骨折|今天在我这里|只要.*米|块钱", re.IGNORECASE),
            SalesStage.BONUS_STACKING: re.compile(r"再送|加送|不仅.*还|体验装|一送一|赠品|全套|免费带走", re.IGNORECASE),
            SalesStage.URGENCY_SCARCITY: re.compile(r"最后.*单|库存|只有|手速|抢完|下架|不补|绝版|没抢到|准备好", re.IGNORECASE),
            SalesStage.CALL_TO_ACTION: re.compile(r"5.*4.*3.*2.*1|上车|去拍|小黄车|.*号链接|开链接|下方", re.IGNORECASE),
            SalesStage.RISK_REVERSAL: re.compile(r"运费险|包退|无理由|已拍|优先发|试穿|邮费我出|放心|售后", re.IGNORECASE)
        }
        
        self.system_prompt = """
你是一个电商直播话术阶段意图分类引擎。以下是12个可能的话术阶段枚举名及其含义：
1. HOOK_RETENTION (悬念留人: 打断用户划走动作，夸张的福利或留步口令)
2. ENGAGEMENT_TAGGING (互动打标签: 要求观众在评论区输入特定的字词，或者点赞亮灯牌)
3. PAIN_POINT (痛点挖掘: 描述观众的生活困扰、瑕疵或不便之处)
4. SOLUTION_ITCH (给出方案: 描绘使用产品后的理想状态，引出产品)
5. CORE_ENDORSEMENT (核心卖点与极强背书: 强调核心技术/成分、销量、专柜同源等)
6. VISUAL_PROOF (场景验货与视觉冲击: 正在进行的实地测试、破坏性实验或前后对比)
7. PRICE_ANCHOR (竞品对比与高价锚点: 抛出极其高昂的市场原价，或对比渠道价格)
8. PRICE_REVEAL (价格揭秘与破底价: 突然宣布极其低廉的直播间专属价格，只要多少)
9. BONUS_STACKING (赠品叠加: 宣布价格之后，连续增加额外的体验装、买一送一等)
10. URGENCY_SCARCITY (限时限量造成恐慌: 强调库存极少，最后几单，不补货，准备好手速)
11. CALL_TO_ACTION (终极逼单/倒数上链接: 清晰的倒计时(54321)以及明确去拍几号链接上车)
12. RISK_REVERSAL (极限售后与打消疑虑: 承诺运费险，号召买过的扣字，七天无理由等)

请根据传入的主播最近数句话的脱口而出(按时间排序，最后一句权重最大)，判断主播此刻正在使用以上12个转化漏斗中的哪一个阶段。
请只输出相应的英文枚举名称。例如：PRICE_REVEAL
如果上下文与以上完全无关，请仅输出：UNKNOWN。
你的输出绝对不能包含任何其他解释性中文字符、符号。
"""

    def update_from_asr(self, text: str):
        """兼容老版入口"""
        if not text or not text.strip():
            return

        self.last_speech_time = time.time()
        self.context_buffer.append(text.strip())
        
        new_stage = self._infer_stage()
        if new_stage and new_stage != SalesStage.UNKNOWN:
            self._set_stage(new_stage)

    def _infer_stage(self) -> SalesStage:
        if not self.context_buffer:
            return SalesStage.UNKNOWN

        context_str = " | ".join(self.context_buffer)
        
        # LLM 去抖：同阶段 10 秒内不重复调用 LLM，直接走正则
        if self.client and (time.time() - self._last_llm_call_time > 10):
            try:
                self._last_llm_call_time = time.time()
                response = self.client.chat.completions.create(
                    model=self.app_config.LLM_MODEL,
                    messages=[
                        {"role": "system", "content": self.system_prompt},
                        {"role": "user", "content": f"对话摘要: [{context_str}]"}
                    ],
                    max_tokens=20,
                    timeout=2.0,
                    temperature=0.0
                )
                result_text = response.choices[0].message.content.strip().upper()
                try:
                    return SalesStage[result_text]
                except KeyError:
                    logger.debug("LLM 输出未知阶段: %s，切入正则兜底。", result_text)
            except Exception as e:
                logger.debug("LLM 请求异常或超时 (%s)，切入正则兜底。", str(e))
        
        return self._fallback_determine_stage()

    def _fallback_determine_stage(self) -> SalesStage:
        if not self.context_buffer:
            return SalesStage.UNKNOWN
            
        latest_text = self.context_buffer[-1]
        for stage, pattern in self.fallback_patterns.items():
            if pattern.search(latest_text):
                logger.debug("正则命中[单句]: %s", stage.name)
                return stage
                
        context_str = " ".join(self.context_buffer)
        for stage, pattern in self.fallback_patterns.items():
            if pattern.search(context_str):
                logger.debug("正则命中[全文]: %s", stage.name)
                return stage
                
        return SalesStage.UNKNOWN

    def _set_stage(self, new_stage: SalesStage):
        if self.current_stage != new_stage:
            logger.info("销售漏斗跃迁: [%s] -> [%s]", self.current_stage.name, new_stage.name)
            self.current_stage = new_stage
            if self.on_stage_change:
                self.on_stage_change(self.current_stage.name)

    def get_current_stage(self) -> str:
        return self.current_stage.name

    def check_silence_timeout(self):
        if self.current_stage == SalesStage.HOOK_RETENTION:
            return

        elapsed = time.time() - self.last_speech_time
        if elapsed > self.silence_timeout:
            logger.warning("长时间未检测到语音(%.1fs > %ds)，阶段强制重置[HOOK_RETENTION]！", elapsed, self.silence_timeout)
            self._set_stage(SalesStage.HOOK_RETENTION)
            self.last_speech_time = time.time()
            self.context_buffer.clear()

def run_strategy_mock(strategy_obj: SalesStrategy, asr_queue):
    logger.info("销售策略12阶段隐式引擎线程已启动...")
    while True:
        try:
            text = asr_queue.get(timeout=2.0)
            if text:
                logger.debug("引擎截获 ASR 缓冲流: %s", text)
                strategy_obj.update_from_asr(text)
        except queue.Empty:
            pass
        except Exception as e:
            logger.error("策略引擎异常: %s", e)
        strategy_obj.check_silence_timeout()
