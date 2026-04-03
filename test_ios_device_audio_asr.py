#!/usr/bin/env python3
"""
test_ios_device_audio_asr.py — iOS设备检测、连接、音频录制和ASR识别综合测试

测试流程：
1. 自动检测iOS设备（WDA + 音频设备）
2. 连接iOS设备
3. 启动音频录制（USB音频流）
4. 实时ASR识别（FunASR）
5. 运行3分钟测试直播间语音识别

使用前提：
- iPhone通过USB连接到Mac
- iPhone上安装并运行WDA (WebDriverAgent)
- 在「音频MIDI设置」中启用iPhone音频设备
- 确保安装了pyaudio, wda, funasr等依赖
"""

import sys
import os
import time
import logging
import signal
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from core.device_factory import DeviceController
from core.audio_listener import AudioListener
from config.settings import AppConfig
from utils.logger import setup_logger

logger = setup_logger(__name__)

class IOSAudioASRTest:
    def __init__(self):
        self.device_controller = None
        self.audio_listener = None
        self.recognized_texts = []
        self.is_running = False

    def setup_signal_handler(self):
        """设置信号处理器以优雅退出"""
        def signal_handler(signum, frame):
            logger.info("收到退出信号，正在清理...")
            self.cleanup()
            sys.exit(0)

        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)

    def test_device_detection(self):
        """测试1：设备自动检测"""
        logger.info("=" * 60)
        logger.info("📱 测试1：iOS设备自动检测")
        logger.info("=" * 60)

        try:
            config = AppConfig()
            config.DEVICE_TYPE = "ios"  # 强制指定iOS设备

            logger.info("🔍 正在检测iOS设备...")
            self.device_controller = DeviceController(mode="ios", config=config)

            if self.device_controller.is_ios:
                logger.info("✅ iOS设备检测成功")
                logger.info(f"📱 设备信息: {self.device_controller.get_device_info()}")
                return True
            else:
                logger.error("❌ 未检测到iOS设备")
                return False

        except Exception as e:
            logger.error(f"❌ 设备检测失败: {e}")
            return False

    def test_device_connection(self):
        """测试2：设备连接测试"""
        logger.info("=" * 60)
        logger.info("🔗 测试2：iOS设备连接测试")
        logger.info("=" * 60)

        if not self.device_controller:
            logger.error("❌ 设备控制器未初始化")
            return False

        try:
            # 测试连接状态
            if self.device_controller.is_alive():
                logger.info("✅ iOS设备连接正常")

                # 测试截图功能
                screenshot = self.device_controller.screenshot()
                if screenshot:
                    logger.info("✅ 设备截图功能正常")
                    # 保存测试截图
                    screenshot.save("/tmp/ios_test_screenshot.png")
                    logger.info("📸 测试截图已保存到 /tmp/ios_test_screenshot.png")
                else:
                    logger.warning("⚠️ 设备截图功能异常")

                return True
            else:
                logger.error("❌ iOS设备连接异常")
                return False

        except Exception as e:
            logger.error(f"❌ 设备连接测试失败: {e}")
            return False

    def test_audio_device_detection(self):
        """测试3：音频设备检测"""
        logger.info("=" * 60)
        logger.info("🎧 测试3：iPhone音频设备检测")
        logger.info("=" * 60)

        try:
            from core.apple_device_controller import check_iphone_audio_device
            audio_device = check_iphone_audio_device()

            if audio_device:
                logger.info(f"✅ 检测到iPhone音频设备: {audio_device}")
                return True
            else:
                logger.error("❌ 未检测到iPhone音频设备")
                logger.info("💡 请检查：")
                logger.info("   1. iPhone通过USB连接到Mac")
                logger.info("   2. 在「音频MIDI设置」中启用iPhone音频设备")
                logger.info("   3. 确保安装了pyaudio: pip install pyaudio")
                return False

        except Exception as e:
            logger.error(f"❌ 音频设备检测失败: {e}")
            return False

    def test_audio_recording(self):
        """测试4：音频录制功能"""
        logger.info("=" * 60)
        logger.info("🎙️ 测试4：iOS音频录制功能")
        logger.info("=" * 60)

        if not hasattr(self.device_controller, '_impl') or not self.device_controller._impl:
            logger.error("❌ 设备控制器未正确初始化")
            return False

        try:
            # 创建音频输出目录
            output_dir = "/tmp/ios_audio_test"
            os.makedirs(output_dir, exist_ok=True)

            # 启动音频录制
            logger.info("🎙️ 启动音频录制（5秒测试）...")
            success = self.device_controller._impl.start_audio_recording(
                chunk_seconds=5,
                output_dir=output_dir
            )

            if success:
                logger.info("✅ 音频录制启动成功")
                logger.info(f"📁 音频文件将保存到: {output_dir}")

                # 等待10秒录制
                logger.info("⏳ 录制中，请对着iPhone说话...")
                time.sleep(10)

                # 停止录制
                self.device_controller._impl.stop_audio_recording()
                logger.info("✅ 音频录制已停止")

                # 检查是否生成了音频文件
                audio_files = list(Path(output_dir).glob("*.wav"))
                if audio_files:
                    logger.info(f"✅ 生成了 {len(audio_files)} 个音频文件:")
                    for audio_file in audio_files:
                        file_size = audio_file.stat().st_size
                        logger.info(f"   📄 {audio_file.name} ({file_size} bytes)")
                    return True
                else:
                    logger.warning("⚠️ 未生成音频文件")
                    return False
            else:
                logger.error("❌ 音频录制启动失败")
                return False

        except Exception as e:
            logger.error(f"❌ 音频录制测试失败: {e}")
            return False

    def on_speech_recognized(self, text: str):
        """语音识别回调函数"""
        self.recognized_texts.append(text)
        timestamp = time.strftime("%H:%M:%S")
        logger.info(f"🎙️ [{timestamp}] [{len(self.recognized_texts):03d}] {text}")

    def test_asr_integration(self):
        """测试5：ASR集成测试"""
        logger.info("=" * 60)
        logger.info("🗣️ 测试5：语音识别(ASR)集成测试")
        logger.info("=" * 60)

        try:
            config = AppConfig()

            # 初始化音频监听器（强制使用SCK引擎和本地ASR）
            logger.info("🎧 初始化音频监听器...")
            self.audio_listener = AudioListener(
                force_engine="sck",  # 使用SCK引擎捕获macOS系统音频
                app_config=config,
                asr_engine="local"  # 使用本地FunASR
            )

            logger.info(f"🎵 音频引擎: {self.audio_listener.engine}")

            # 设置语音识别回调
            def speech_callback(text: str):
                self.on_speech_recognized(text)

            # 启动语音识别
            logger.info("🗣️ 启动语音识别...")
            self.audio_listener.start_listening(callback=speech_callback)

            logger.info("✅ 语音识别已启动")
            logger.info("🎙️ 请对着iPhone说话，系统将实时识别并显示...")

            return True

        except Exception as e:
            logger.error(f"❌ ASR集成测试失败: {e}")
            return False

    def run_3min_live_test(self):
        """测试6：2分钟直播间语音识别测试"""
        logger.info("=" * 60)
        logger.info("🎬 测试6：2分钟直播间语音识别测试")
        logger.info("=" * 60)

        if not self.audio_listener:
            logger.error("❌ 音频监听器未初始化，请先运行ASR测试")
            return False

        try:
            start_time = time.time()
            end_time = start_time + 120  # 2分钟

            logger.info("🎬 开始2分钟直播间语音识别测试...")
            logger.info("🎙️ 请确保iPhone正在播放直播间声音")
            logger.info("⏰ 测试将持续2分钟，期间会实时显示识别结果")

            initial_count = len(self.recognized_texts)

            while time.time() < end_time:
                elapsed = int(time.time() - start_time)
                remaining = 120 - elapsed

                if elapsed % 30 == 0:  # 每30秒报告一次进度
                    current_count = len(self.recognized_texts)
                    new_recognitions = current_count - initial_count
                    logger.info(f"⏱️ 已运行 {elapsed}s，还剩 {remaining}s | 累计识别 {new_recognitions} 条语音")

                time.sleep(1)

            # 测试结束
            final_count = len(self.recognized_texts)
            total_recognitions = final_count - initial_count

            logger.info("=" * 60)
            logger.info("🎬 2分钟测试完成！")
            logger.info(f"📊 统计结果:")
            logger.info(f"   🎙️ 累计识别语音: {total_recognitions} 条")
            logger.info(f"   📝 总识别文本数: {final_count} 条")
            logger.info(f"   ⏱️ 平均识别频率: {total_recognitions / 2:.1f} 条/分钟")

            if total_recognitions > 0:
                logger.info("✅ 语音识别功能正常！")
                return True
            else:
                logger.warning("⚠️ 在2分钟测试期间未识别到语音")
                logger.info("💡 请检查：")
                logger.info("   1. iPhone是否正在播放声音")
                logger.info("   2. 音频设备连接是否正常")
                logger.info("   3. FunASR模型是否正确加载")
                return False

        except Exception as e:
            logger.error(f"❌ 2分钟测试失败: {e}")
            return False

    def cleanup(self):
        """清理资源"""
        logger.info("🧹 正在清理资源...")

        if self.audio_listener:
            try:
                self.audio_listener.stop_listening()
                logger.info("✅ 音频监听器已停止")
            except Exception as e:
                logger.error(f"停止音频监听器失败: {e}")

        if self.device_controller and hasattr(self.device_controller, '_impl'):
            try:
                self.device_controller._impl.stop_audio_recording()
                self.device_controller._impl.cleanup()
                logger.info("✅ 设备控制器已清理")
            except Exception as e:
                logger.error(f"清理设备控制器失败: {e}")

        logger.info("🧹 资源清理完成")

    def run_all_tests(self):
        """运行所有测试"""
        self.setup_signal_handler()

        logger.info("🚀 开始iOS设备音频ASR综合测试")
        logger.info("按 Ctrl+C 可以随时退出测试")
        logger.info("")

        test_results = []

        # 测试1：设备检测
        test_results.append(("设备检测", self.test_device_detection()))

        # 测试2：设备连接
        if test_results[-1][1]:  # 如果设备检测成功
            test_results.append(("设备连接", self.test_device_connection()))
        else:
            test_results.append(("设备连接", False))

        # 测试3：音频设备检测
        test_results.append(("音频设备检测", self.test_audio_device_detection()))

        # 测试4：音频录制
        if test_results[0][1] and test_results[2][1]:  # 如果设备和音频都检测成功
            test_results.append(("音频录制", self.test_audio_recording()))
        else:
            test_results.append(("音频录制", False))

        # 测试5：ASR集成
        test_results.append(("ASR集成", self.test_asr_integration()))

        # 测试6：3分钟直播测试
        if test_results[-1][1]:  # 如果ASR集成成功
            test_results.append(("3分钟直播测试", self.run_3min_live_test()))
        else:
            test_results.append(("3分钟直播测试", False))

        # 输出测试总结
        logger.info("=" * 60)
        logger.info("📊 测试结果总结")
        logger.info("=" * 60)

        passed = 0
        total = len(test_results)

        for test_name, result in test_results:
            status = "✅ 通过" if result else "❌ 失败"
            logger.info(f"{test_name}: {status}")
            if result:
                passed += 1

        logger.info("-" * 60)
        logger.info(f"总体结果: {passed}/{total} 项测试通过")

        if passed == total:
            logger.info("🎉 所有测试通过！iOS设备音频ASR功能正常")
        elif passed >= 4:
            logger.info("👍 大部分测试通过，功能基本正常")
        else:
            logger.info("⚠️ 部分测试失败，请检查配置和环境")

        return passed == total

def main():
    """主函数"""
    # 设置日志
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S"
    )

    # 创建测试实例
    test = IOSAudioASRTest()

    try:
        # 运行所有测试
        success = test.run_all_tests()
        return 0 if success else 1

    except KeyboardInterrupt:
        logger.info("\n用户中断测试")
        test.cleanup()
        return 1

    except Exception as e:
        logger.error(f"测试过程中发生未预期的错误: {e}")
        test.cleanup()
        return 1

if __name__ == "__main__":
    sys.exit(main())