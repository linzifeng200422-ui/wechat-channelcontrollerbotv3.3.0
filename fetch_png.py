import zlib, base64, urllib.request, os

with open('/Users/linzifeng/Desktop/反重力/视频号场控机器人v2.2/chart.mmd', 'r', encoding='utf-8') as f:
    text = f.read()

# Replace any accidental wrong bracket closures from quick draft
text = text.replace('IF_Adb{"[判断] ADB连通?"]:::ifNode', 'IF_Adb{"[判断] ADB连通?"}:::ifNode')
text = text.replace('IF_Filter{"[过滤] 有重复或自言语?"]:::ifNode', 'IF_Filter{"[过滤] 有重复或自言语?"}:::ifNode')
text = text.replace('IF_OcrFail{"[判断] 实时OCR视觉遮挡?"]:::ifNode', 'IF_OcrFail{"[判断] 实时OCR视觉遮挡?"}:::ifNode')
text = text.replace('W_GC{"[判断] 开播满5分钟?"]:::ifNode', 'W_GC{"[判断] 开播满5分钟?"}:::ifNode')
text = text.replace('W_CheckThread{"[判断] 5大线程有死锁悬停?"]:::ifNode', 'W_CheckThread{"[判断] 5大线程有死锁悬停?"}:::ifNode')
text = text.replace('IF_AdbWatch{"[判断] ADB 隧道断链?"]:::ifNode', 'IF_AdbWatch{"[判断] ADB 隧道断链?"}:::ifNode')

# Use kroki to generate a PNG
compressed = zlib.compress(text.encode('utf-8'), 9)
encoded = base64.urlsafe_b64encode(compressed).decode('ascii')
url = f"https://kroki.io/mermaid/png/{encoded}"

print("Fetching PNG from kroki.io...")
req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla'})
try:
    with urllib.request.urlopen(req) as r:
        data = r.read()
    
    out = "/Users/linzifeng/Desktop/反重力/视频号场控机器人v2.2/v2.2_全链架构大图.png"
    with open(out, 'wb') as f:
        f.write(data)
    
    # 强制让 macOS Finder 用默认图片查看器（即预览 Preview.app）打开 PNG 图片
    os.system(f'open "{out}"')
    print("PNG saved and opened.")
except Exception as e:
    print("Failed pulling PNG:", e)
