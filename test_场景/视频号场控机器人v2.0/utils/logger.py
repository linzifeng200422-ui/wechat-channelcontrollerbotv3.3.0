import logging
import os

from dotenv import load_dotenv

# 加载 .env 环境变量
load_dotenv()

# 日志配置
LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()


def setup_logger(name: str) -> logging.Logger:
    """初始化日志记录器"""
    logger = logging.getLogger(name)
    logger.setLevel(LOG_LEVEL)

    # 控制台输出
    ch = logging.StreamHandler()
    ch.setLevel(LOG_LEVEL)
    formatter = logging.Formatter(LOG_FORMAT)
    ch.setFormatter(formatter)

    if not logger.handlers:
        logger.addHandler(ch)

    return logger
