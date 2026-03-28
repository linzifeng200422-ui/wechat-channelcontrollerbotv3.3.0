import sys
import os
from dotenv import load_dotenv

sys.path.append("/Users/linzifeng/Desktop/反重力/视频号场控机器人v2.2.9")
load_dotenv("/Users/linzifeng/Desktop/反重力/视频号场控机器人v2.2.9/.env")

from core.responder import Responder
from core.emotion_text import EmotionText

print(f"Load dotenv done. API_KEY: {os.getenv('LLM_API_KEY')[:5] if os.getenv('LLM_API_KEY') else 'None'}")
r = Responder()
emo_msg = EmotionText("主播你好，这个西瓜保熟吗？", "NEUTRAL")
print("calling generate_reply...")
reply = r.generate_reply(username="主播", message=emo_msg, sales_stage="默认阶段")
print(f"Reply: {reply}")
