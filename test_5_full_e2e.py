"""
test_5_full_e2e.py — 全链路端到端测试

完整流水线：
  scrcpy 采集模拟器音频
    → FunASR 流式识别主播语音
    → SalesStrategy 判断当前销售阶段
    → 每 N 秒主动发一条与阶段匹配的弹幕
    → Responder + qwen3.5-plus 生成话术
    → ADB 点击「聊一聊」→ 粘贴文字 → 点「发送」

使用前：视频号直播已打开，ADB 已连接
Ctrl+C 退出
"""
import sys, os, time, logging, threading
from collections import deque
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s"
)
# 压制 FunASR 的 debug 级噪声
logging.getLogger("root").setLevel(logging.WARNING)
logging.getLogger("jieba").setLevel(logging.WARNING)
logger = logging.getLogger("E2E")

from config.settings import AppConfig
from core.audio_listener import AudioListener
from core.sales_strategy import SalesStrategy
from core.responder import Responder
from core.adb_controller import ADBController

# ── 配置 ────────────────────────────────────────────────────────────
# bot 监听到主播说话后，最短等多少秒再发一条弹幕（防刷屏）
REPLY_INTERVAL = 15       # 秒
# 每次发言以「主播最近说的话」作为弹幕 @ 目标用户
BOT_TARGET_USER = "主播"  # 模拟弹幕用户名，让 Responder 生成对应语境
# ────────────────────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("  全链路 E2E 测试：主播语音 → LLM话术 → ADB自动发弹幕")
    print("=" * 60)
    print()
    print("▶ 模拟器里视频号直播应已打开")
    print("▶ 等待主播或直播中有声音，bot 自动发弹幕")
    print(f"▶ 每 {REPLY_INTERVAL}s 最多发一次")
    print("▶ Ctrl+C 退出")
    print()

    cfg = AppConfig.from_env()
    print(f"[配置] 模型: {cfg.LLM_MODEL} | Bot昵称: {cfg.BOT_NICKNAME or '(未设置)'}")
    print()

    # ── 初始化各模块 ─────────────────────────────────────────────────
    print("[1/4] 连接 ADB...")
    try:
        adb = ADBController()
        print(f"      ✅ ADB 已连接: {adb.device}")
    except Exception as e:
        print(f"      ❌ ADB 失败: {e}")
        return

    print("[2/4] 初始化 Responder（后台预热 EasyOCR）...")
    responder = Responder(app_config=cfg, adb=adb)

    print("[3/4] 初始化销售策略引擎...")
    strategy = SalesStrategy(app_config=cfg, silence_timeout=20)

    last_reply_time = [0.0]
    # 策略6：上下文记忆窗口，保留最近 5 句完整话，提供给大模型更丰满的前情提要
    recent_sentences = deque(maxlen=5)

    def on_stage_change(new_stage):
        print()
        print(f"  🔄 销售阶段跃迁 → [{new_stage}]")
        print()

    strategy.on_stage_change = on_stage_change

    def try_send_reply(stage, context_list):
        """后台线程：根据当前阶段生成并发送一条弹幕"""
        context = " ".join(context_list) if context_list else "直播间互动"
        print()
        print(f"  💬 触发发弹幕 | 阶段: {stage} | 主播最近说: {context[:50]}...")

        # 用主播说的话作为「弹幕内容」，让 LLM 以粉丝视角做呼应
        reply = responder.generate_reply(
            username=BOT_TARGET_USER,
            message=context,
            sales_stage=stage,
        )
        if not reply:
            print("  ⚠️  LLM 无输出，跳过")
            return

        print(f"  🤖 LLM 话术: {reply}")

        # 将 stage 传递给底层发送逻辑（解决 P1）
        result = responder.send_reply(reply, sales_stage=stage)
        if result:
            print(f"  ✅ 弹幕发送成功！")
        else:
            print(f"  ❌ 弹幕发送失败")
        print()

    def on_speech(text: str):
        stage = strategy.get_current_stage()
        print(f"  🎙 [{stage}] 主播说: {text}")

        # 策略6应用：保存完整句子到环形缓冲区
        if text.strip():
            recent_sentences.append(text.strip())

        # 更新销售阶段
        strategy.update_from_asr(text)

        # P2/P3 修复：提前拦截冷却，只有满足冷却条件才向 LLM 发请求并启动线程
        now = time.time()
        # 尝试读取底层的冷却配置，如果没有则用 REPLY_INTERVAL （默认 15s）
        from core.responder import _STAGE_COOLDOWN_MAP
        cooldown = _STAGE_COOLDOWN_MAP.get(stage, REPLY_INTERVAL)
        
        if now - last_reply_time[0] >= cooldown:
            last_reply_time[0] = now
            # 在后台线程尝试发弹幕（避免阻塞 ASR 推断及后续音频收集）
            threading.Thread(target=try_send_reply, args=(stage, list(recent_sentences)), daemon=True).start()

    print("[4/4] 启动音频采集 + FunASR 识别...")
    print("      （使用 ScreenCaptureKit 直接采集 macOS 系统音频，无需声卡/麦克风）")
    print()

    try:
        # ScreenCaptureKit 引擎：通过 SystemAudioDump 二进制采集系统音频
        audio = AudioListener(force_engine="sck")
        audio.start_listening(callback=on_speech)
        print("✅ 全链路启动完成，正在监听直播声音...\n")

        while True:
            strategy.check_silence_timeout()
            time.sleep(1)

    except KeyboardInterrupt:
        print()
        print("用户中止测试。")
        audio.stop_listening()
        print(f"最终阶段: {strategy.get_current_stage()}")

if __name__ == "__main__":
    main()
