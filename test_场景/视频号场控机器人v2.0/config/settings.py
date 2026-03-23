import os

from dotenv import load_dotenv

load_dotenv()


class Config:
  """应用程序统一配置类

  所有属性通过 property 实时读取 os.getenv，
  确保 load_dotenv(override=True) 后立刻生效，支持 Web UI 热更新。
  """

  @property
  def ADB_DEVICE(self):
    return os.getenv("ADB_DEVICE", "127.0.0.1:16384")

  @property
  def LLM_API_KEY(self):
    return os.getenv("LLM_API_KEY", "")

  @property
  def LLM_API_BASE(self):
    return os.getenv("LLM_API_BASE", "https://api.openai.com/v1")

  @property
  def LLM_MODEL(self):
    return os.getenv("LLM_MODEL", "gpt-3.5-turbo")

  @property
  def REPLY_COOLDOWN(self):
    return int(os.getenv("REPLY_COOLDOWN", "5"))

  @property
  def BOT_NICKNAME(self):
    return os.getenv("BOT_NICKNAME", "")

  @property
  def DANMU_REGION(self):
    return os.getenv("DANMU_REGION", "0,1200,750,2200")

  @property
  def CHAT_BTN_POS(self):
    return os.getenv("CHAT_BTN_POS", "60,2470")

  @property
  def SEND_BTN_POS(self):
    return os.getenv("SEND_BTN_POS", "1390,2478")


config = Config()
