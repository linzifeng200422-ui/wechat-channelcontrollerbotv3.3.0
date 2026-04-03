#!/usr/bin/env python3
"""
test_minimax_connection.py — 测试 MiniMax API 连接

参考 OpenClaw 的 MiniMax 配置方式，直接调用 MiniMax API
"""

import os
import sys
from pathlib import Path

# 添加项目根目录到 Python 路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from openai import OpenAI
from config.settings import AppConfig
from utils.logger import setup_logger

logger = setup_logger(__name__)

def test_minimax_connection():
    """测试 MiniMax API 连接"""
    config = AppConfig.from_env()

    # 检查配置
    if not config.LLM_API_KEY or config.LLM_API_KEY == "your_minimax_api_key_here":
        logger.error("❌ 未配置 MiniMax API Key")
        logger.info("请在 .env 文件中设置: LLM_API_KEY=your_actual_api_key")
        logger.info("获取 API Key: https://platform.minimax.chat")
        return False

    logger.info("🔗 测试 MiniMax API 连接...")
    logger.info("API Base: %s", config.LLM_API_BASE)
    logger.info("Model: %s", config.LLM_MODEL)

    try:
        # 创建客户端
        client = OpenAI(
            api_key=config.LLM_API_KEY,
            base_url=config.LLM_API_BASE
        )

        # 发送测试请求
        logger.info("📤 发送测试请求...")
        response = client.chat.completions.create(
            model=config.LLM_MODEL,
            messages=[
                {"role": "user", "content": "你好，请回复'收到'"}
            ],
            max_tokens=100,
            temperature=0.7
        )

        # 检查响应
        if response.choices and len(response.choices) > 0:
            reply = response.choices[0].message.content.strip()
            logger.info("✅ API 连接成功")
            logger.info("📥 响应: %s", reply)
            return True
        else:
            logger.error("❌ API 返回空响应")
            return False

    except Exception as e:
        logger.error("❌ API 连接失败: %s", str(e))

        # 提供常见错误排查
        if "401" in str(e):
            logger.error("🔍 错误排查: API Key 无效，请检查 LLM_API_KEY 配置")
        elif "403" in str(e):
            logger.error("🔍 错误排查: API Key 无权限或已过期")
        elif "404" in str(e):
            logger.error("🔍 错误排查: 模型名称错误，请检查 LLM_MODEL 配置")
        elif "429" in str(e):
            logger.error("🔍 错误排查: 请求频率过高，请稍后重试")
        elif "500" in str(e):
            logger.error("🔍 错误排查: 服务器内部错误，请稍后重试")

        return False

if __name__ == "__main__":
    success = test_minimax_connection()
    sys.exit(0 if success else 1)