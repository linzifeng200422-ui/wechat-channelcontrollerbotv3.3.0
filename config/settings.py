import os
from pathlib import Path
from dotenv import load_dotenv

from utils.logger import setup_logger

logger = setup_logger(__name__)

# ====== 默认值区域 ======
# MiniMax 直接API配置 (参考OpenClaw配置方式)
_HARDCODED_LLM_API_BASE = "https://api.minimax.chat/v1"   # MiniMax API地址 (国内)
# _HARDCODED_LLM_API_BASE = "https://api.minimax.io/v1"  # MiniMax API地址 (海外)
_HARDCODED_LLM_API_KEY = ""    # 需要用户在 .env 中配置 MiniMax API Key
_HARDCODED_LLM_MODEL = "MiniMax-M2.7"      # MiniMax M2.7 模型
_HARDCODED_ASR_API_KEY = ""    # ASR API Key (暂时留空)
_HARDCODED_ASR_ENGINE = "openai_whisper"  # 默认使用 OpenAI Whisper


class AppConfig:
  """应用程序统一内存配置类 (依赖注入专用)

  配置优先级: .env.enc 加密文件 > .env 明文 > 硬编码默认值
  敏感字段(API Key/Base/Model)硬编码在代码中，客户端 .env 无需填写。
  """
  def __init__(self):
    self.ADB_DEVICE = "127.0.0.1:16384"
    self.DEVICE_TYPE = "auto"  # auto | ios | android
    self.IOS_WIFI_IP = ""  # 留空自动扫描
    # 硬编码的 API 配置（指向你的 CF Worker 中转站）
    self.LLM_API_KEY = _HARDCODED_LLM_API_KEY
    self.LLM_API_BASE = _HARDCODED_LLM_API_BASE
    self.LLM_MODEL = _HARDCODED_LLM_MODEL
    self.REPLY_COOLDOWN = 5
    self.GUARANTEED_REPLY_MINS = 0  # 兜底发弹幕，0=关闭，>0=多少分钟强制发一条
    self.BOT_NICKNAME = ""
    self.BOT_PERSONA = (
      "你是一个正在看直播的普通消费者，对主播介绍的商品很感兴趣。"
      "你的回复必须像真实买家的自然反应：好奇提问、惊喜赞叹、犹豫纠结、果断下单。"
      "注意：绝对不要用场控/托的口吻（如'左下角抢''手慢无''冲冲冲'这类煽动性话术）。"
      "要像一个真实的人在直播间打字聊天，口语化、随意、15字以内。"
    )
    self.PRODUCT_INFO = "直播间主推爆款"
    self.DANMU_REGION = "0,1200,750,2200"
    self.CHAT_BTN_POS = "60,2470"
    self.SEND_BTN_POS = "1390,2478"
    # 语音识别引擎: cloud(阿里百炼API) / local(本地FunASR)
    self.ASR_ENGINE = _HARDCODED_ASR_ENGINE
    # ASR 独立 key（标准百炼 key，直连 dashscope.aliyuncs.com）
    self.ASR_API_KEY = _HARDCODED_ASR_API_KEY

  @classmethod
  def from_env(cls):
    """加载配置: 优先 .env.enc 加密文件，其次 .env 明文"""
    cfg = cls()
    project_root = Path(__file__).resolve().parent.parent
    enc_path = project_root / ".env.enc"
    env_path = project_root / ".env"

    env_vars = {}

    # 优先尝试加密配置
    if enc_path.exists():
      try:
        from config.crypto import decrypt_env
        env_vars = decrypt_env(enc_path)
        logger.info("从加密配置 .env.enc 加载")
        # 将解密内容注入 os.environ（供其他模块读取）
        for k, v in env_vars.items():
          os.environ.setdefault(k, v)
      except PermissionError as e:
        logger.error("加密配置解密失败: %s", e)
      except Exception as e:
        logger.warning("加密配置加载异常: %s，回退到明文 .env", e)

    # 回退到明文 .env
    if not env_vars and env_path.exists():
      load_dotenv(env_path)
      logger.info("从明文 .env 加载配置")

    # 客户可配项（从 .env/.env.enc 读取，允许覆盖默认值）
    cfg.ADB_DEVICE = os.getenv("ADB_DEVICE", cfg.ADB_DEVICE)
    cfg.DEVICE_TYPE = os.getenv("DEVICE_TYPE", cfg.DEVICE_TYPE)
    cfg.IOS_WIFI_IP = os.getenv("IOS_WIFI_IP", cfg.IOS_WIFI_IP)
    cfg.REPLY_COOLDOWN = int(os.getenv("REPLY_COOLDOWN", cfg.REPLY_COOLDOWN))
    cfg.GUARANTEED_REPLY_MINS = int(os.getenv("GUARANTEED_REPLY_MINS", cfg.GUARANTEED_REPLY_MINS))
    cfg.BOT_NICKNAME = os.getenv("BOT_NICKNAME", cfg.BOT_NICKNAME)
    cfg.BOT_PERSONA = os.getenv("BOT_PERSONA", cfg.BOT_PERSONA)
    cfg.PRODUCT_INFO = os.getenv("PRODUCT_INFO", cfg.PRODUCT_INFO)
    cfg.DANMU_REGION = os.getenv("DANMU_REGION", cfg.DANMU_REGION)
    cfg.CHAT_BTN_POS = os.getenv("CHAT_BTN_POS", cfg.CHAT_BTN_POS)
    cfg.SEND_BTN_POS = os.getenv("SEND_BTN_POS", cfg.SEND_BTN_POS)

    # 敏感项：优先用硬编码值，.env 可覆盖（方便你本地调试）
    cfg.LLM_API_KEY = os.getenv("LLM_API_KEY", cfg.LLM_API_KEY)
    cfg.LLM_API_BASE = os.getenv("LLM_API_BASE", cfg.LLM_API_BASE)
    cfg.LLM_MODEL = os.getenv("LLM_MODEL", cfg.LLM_MODEL)
    cfg.ASR_ENGINE = os.getenv("ASR_ENGINE", cfg.ASR_ENGINE)
    cfg.ASR_API_KEY = os.getenv("ASR_API_KEY", cfg.ASR_API_KEY)
    return cfg

# 删除全局导出的 global config 单例，
# 要求所有调用方必须接收 AppConfig 对象实例，强制实施依赖注入
