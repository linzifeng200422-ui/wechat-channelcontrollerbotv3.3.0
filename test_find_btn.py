import sys
from pathlib import Path
sys.path.append(str(Path.cwd()))
import numpy as np
import easyocr
from PIL import Image

def debug_ocr():
    reader = easyocr.Reader(['ch_sim', 'en'], gpu=False)
    img = Image.open('debug_screen.png')
    arr = np.array(img)
    print("Original shape:", arr.shape)
    h, w = arr.shape[:2]
    
    crop_y = int(h * 0.5)
    cropped = arr[crop_y:, :, :]
    print("Cropped shape (no resize):", cropped.shape)
        
    results = reader.readtext(cropped)
    for res in results:
        if "聊" in res[1] or "说点" in res[1] or "参与" in res[1]:
            print(" ->", res[1], res[2])
        
if __name__ == "__main__":
    debug_ocr()
