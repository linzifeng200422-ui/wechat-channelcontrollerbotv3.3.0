import sys

import easyocr

from utils.logger import setup_logger
from core.adb_controller import ADBController
from core.listener import DanmuListener
from core.responder import Responder

logger = setup_logger(__name__)


def main():
    logger.info("启动视频号直播间场控机器人 v2.0 (OCR 模式)...")

    # 共享 ADBController 实例，避免创建多个 ADB 连接
    adb = ADBController()

    # 共享 EasyOCR 实例，listener 和 responder 共用（避免加载两次模型）
    logger.info("初始化 EasyOCR 模型...")
    ocr_reader = easyocr.Reader(['ch_sim'], gpu=False, verbose=False)
    logger.info("EasyOCR 初始化完成")

    responder = Responder(adb=adb, ocr_reader=ocr_reader)
    listener = DanmuListener(adb=adb, ocr_reader=ocr_reader)

    def handle_new_danmu(username: str, message: str):
        """弹幕处理统一回调"""
        try:
            reply = responder.generate_reply(username, message)
            if reply:
                responder.send_reply(reply)
        except Exception as e:
            logger.error("处理弹幕异常: %s", e)

    try:
        listener.start_listening(callback=handle_new_danmu)
    except Exception as e:
        logger.error("机器人运行发生致命异常: %s", e)
        sys.exit(1)


if __name__ == '__main__':
    main()
