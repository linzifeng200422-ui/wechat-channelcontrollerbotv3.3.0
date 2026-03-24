import sys
from pathlib import Path
sys.path.append(str(Path.cwd()))
import numpy as np
import easyocr
from PIL import Image, ImageDraw

def test_visual_anchor():
    reader = easyocr.Reader(['ch_sim', 'en'], gpu=False)
    img = Image.open('step3_with_input.png')
    arr = np.array(img)
    h, w = arr.shape[:2]
    
    crop_y = int(h * 0.5)
    cropped = arr[crop_y:, :, :]
    
    reply_text = "想买"
    print(f"Screen size: {w}x{h}, searching for '{reply_text}'")
    
    results = reader.readtext(cropped)
    target_bbox = None
    for (bbox, text, conf) in results:
        if reply_text in text or text in reply_text:
            print(f"Found typed text '{text}' at {bbox}")
            target_bbox = bbox
            break
            
    if target_bbox:
        xs = [p[0] for p in target_bbox]
        ys = [p[1] for p in target_bbox]
        
        # Original coordinates
        y_center = int((min(ys) + max(ys)) / 2) + crop_y
        
        # Send button is usually at the far right of the screen on the same Y-axis
        # Let's say right edge minus 6% of screen width
        send_x = int(w * 0.92)
        send_y = y_center
        
        print(f"Dynamic Send Button Coordinate calculated as: ({send_x}, {send_y})")
        
        # Draw it for visual verification
        draw = ImageDraw.Draw(img)
        r = 15
        draw.ellipse((send_x-r, send_y-r, send_x+r, send_y+r), fill="red")
        img.save("step3_annotated.png")
        print("Saved annotated image.")
        
    else:
        print("Failed to find typed text anchor.")

if __name__ == "__main__":
    test_visual_anchor()
