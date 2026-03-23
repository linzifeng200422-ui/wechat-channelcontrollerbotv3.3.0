import os
import sys
import time
from pathlib import Path

# 添加项目根目录到 sys.path
BASE_DIR = Path("/Users/linzifeng/Desktop/反重力/视频号场控机器人v2.2")
sys.path.append(str(BASE_DIR))

from config.settings import AppConfig
from core.adb_controller import ADBController
from core.responder import Responder
from utils.logger import setup_logger

logger = setup_logger("TestSimulateSend")

def main():
    logger.info("====================================")
    logger.info("开始测试：模拟器路线发三次'想买'，间隔10s")
    logger.info("====================================")
    
    config = AppConfig.from_env()
    adb = ADBController(config=config)
    
    # 【强制】走到模拟器的极简防退分支
    # 由于不按 BACK，模拟器就不会退出直播间
    original_is_physical = adb.is_physical_device
    adb.is_physical_device = False
    logger.info(f"强制设定 adb.is_physical_device = False (原值: {original_is_physical})")
    
    responder = Responder(app_config=config, adb=adb)
    
    for i in range(1, 4):
        msg = "想买"
        logger.info(f"\n---> [第 {i} 次发送] 准备发送消息内容: '{msg}'")
        
        # 直接调用底层的 _do_send，只执行最核心的: 点击 → 粘贴 → 点击发送 → 验证效果
        # 跳过了冷却时间、去重(Jaccard校验)机制以及防封限制，保证必定尝试发出去。
        try:
            # 记录发送前的时间以便分析
            start_t = time.time()
            success = responder._do_send(msg)
            cost_t = time.time() - start_t
            
            logger.info(f"---> [第 {i} 次] 结果: {success}, 耗时: {cost_t:.2f}s")
        except Exception as e:
            logger.error(f"---> [第 {i} 次] 发生异常: {e}")
            
        if i < 3:
            logger.info("🕒 等待 10 秒后进行下一次发送...\n")
            time.sleep(10)

    logger.info("测试脚本执行完毕。")

if __name__ == "__main__":
    main()
