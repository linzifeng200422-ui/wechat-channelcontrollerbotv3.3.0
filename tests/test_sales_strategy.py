import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))

from core.sales_strategy import SalesStrategy, SalesStage
import logging
import time

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("test")

def main():
    engine = SalesStrategy()
    
    sentences = [
        "停！别走！今天只要你在直播间，衣服送你！",
        "想要的扣‘想要’！",
        "是不是脸很黄很垮？",
        "想象一下光泽度拉满的感觉，立竿见影！",
        "同款玻色因，全网突破100万单！",
        "眼见为实，直接倒水测试！",
        "平时起步价至少899！",
        "今天不要899，只要99骨折带走！",
        "再送三个体验装，买一送一！",
        "最后50单，抢完直接下架不补！",
        "5、4、3、2、1！上车去拍1号链接！",
        "已拍优先发！送运费险包退！"
    ]
    
    logger.info("=== 测试双轨机制 (LLM/正则) 每句话判定 ===")
    for text in sentences:
        logger.info(f"-> 喂入 ASR: {text}")
        engine.update_from_asr(text)
        time.sleep(0.5)
    
    logger.info("=== 断开 LLM，测试正则回落兜底 ===")
    engine.client = None
    engine.update_from_asr("不要899只要99块钱直接带走")
    logger.info(f"断网重试期望输出 PRICE_REVEAL，实际当前引擎记录的状态：{engine.get_current_stage()}")

if __name__ == '__main__':
    main()
