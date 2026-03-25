import requests
import time

print("Calling /api/start...")
try:
    res = requests.post("http://127.0.0.1:8080/api/start", json={
        "adb_device": "emulator-5554",
        "bot_nickname": "test",
        "bot_persona": "test",
        "product_info": "test",
        "reply_cooldown": 20,
        "guaranteed_reply_mins": 0,
        "strategies": {}
    })
    print(res.json())
except Exception as e:
    print(e)
