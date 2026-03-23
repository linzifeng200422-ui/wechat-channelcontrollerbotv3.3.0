import subprocess
import time

print("Starting strict 5 minute run of main.py...")
with open("strict_5min.log", "w") as f:
    p = subprocess.Popen(["./venv/bin/python3", "main.py"], stdout=f, stderr=subprocess.STDOUT)
    
    # 强制等待 300 秒
    time.sleep(300)
    
    print("5 minutes passed. Terminating main.py...")
    p.terminate()
    p.wait()
    print("Done!")
