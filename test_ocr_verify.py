import sys
from pathlib import Path
sys.path.append(str(Path.cwd()))
import numpy as np
import easyocr
from PIL import Image

def debug_ocr_verify():
    reader = easyocr.Reader(['ch_sim', 'en'], gpu=False)
    img = Image.open('debug_screen.png')
    arr = np.array(img)
    h, w = arr.shape[:2]
    
    crop_y_start = int(h * 0.4)
    crop_y_end = int(h * 0.9)
    cropped = arr[crop_y_start:crop_y_end, :, :]
        
    results = reader.readtext(cropped)
    for res in results:
        print(" ->", res[1], res[2])
        
if __name__ == "__main__":
    debug_ocr_verify()
