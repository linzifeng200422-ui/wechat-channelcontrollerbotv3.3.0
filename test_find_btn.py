import sys
from pathlib import Path
sys.path.append(str(Path.cwd()))
from config.settings import AppConfig
from core.responder import Responder
import numpy as np
import easyocr
from PIL import Image

app_cfg = AppConfig.from_env()
resp = Responder(app_cfg)
reader = easyocr.Reader(['ch_sim', 'en'], gpu=False)
resp._ocr = reader

img = Image.open('debug_screen.png')
print("Testing find_button_pos")
try:
    pos = resp._find_button_cached_or_ocr(["聊一聊", "说点什么", "参与讨论", "写评论"], img)
    print("Result:", pos)
except Exception as e:
    import traceback
    traceback.print_exc()
