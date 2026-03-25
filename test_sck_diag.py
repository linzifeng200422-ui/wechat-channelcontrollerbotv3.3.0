import time, sys, os, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config.settings import AppConfig
from core.audio_listener import AudioListener

def on_speech(t): print("\n[ASR RECOGNIZED]:", t)

cfg = AppConfig.from_env()
a = AudioListener(force_engine="sck", app_config=cfg)
print("Listening with SCK...")
a.start_listening(callback=on_speech)

for i in range(15):
    time.sleep(1)
    sz = a.audio_queue.qsize()
    # Read one chunk just to check RMS if possible, but actually we don't want to drain the queue 
    # instead of the cloud thread. The cloud thread drains it!
    # So we'll just check if the cloud thread is running. 
    print(f"Sec {i}: queue size {sz}")

a.stop_listening()
