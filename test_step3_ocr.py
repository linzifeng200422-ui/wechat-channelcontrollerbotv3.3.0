import sys
from pathlib import Path
sys.path.append(str(Path.cwd()))
import numpy as np
import easyocr
from PIL import Image

def debug_ocr_step3():
    reader = easyocr.Reader(['ch_sim', 'en'], gpu=False)
    img = Image.open('step3_with_input.png')
    arr = np.array(img)
    h, w = arr.shape[:2]
    
    # Same crop as _find_button_pos
    crop_y = int(h * 0.5)
    cropped = arr[crop_y:, :, :]
        
    results = reader.readtext(cropped)
    for res in results:
        print(" ->", res[1], res[2])
        
if __name__ == "__main__":
    debug_ocr_step3()
