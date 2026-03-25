import subprocess, time, os, sys
import numpy as np

os.chdir('/Users/linzifeng/Desktop/反重力/视频号场控机器人v2.2/视频号场控机器人v2.2.4_staging')
os.system('killall -9 scrcpy SystemAudioDump 2>/dev/null')
time.sleep(1)

print('>>> 启动 scrcpy --audio-source=output ...')
scrcpy = subprocess.Popen(
    ['scrcpy', '-s', 'R5CW22R0Y7V', '--no-video', '--audio-source=output', '--audio-buffer=50'],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
)
time.sleep(3)

sck_bin = 'tools/systemAudioDump/bin/SystemAudioDump'
print(f'>>> 启动新编译的 SCK: {sck_bin}')
sck = subprocess.Popen([sck_bin], stdout=subprocess.PIPE, stderr=subprocess.PIPE)

print('>>> 读取 5 秒数据...')
CHUNK = 9600
total_bytes = 0
nonzero_chunks = 0
start = time.time()
while time.time() - start < 5:
    raw = sck.stdout.read(CHUNK)
    if not raw:
        break
    total_bytes += len(raw)
    safe_len = (len(raw) // 4) * 4
    if safe_len > 0:
        pcm = np.frombuffer(raw[:safe_len], dtype=np.int16)
        if np.any(pcm != 0):
            nonzero_chunks += 1

print(f'  总字节: {total_bytes}')
print(f'  非零 chunk 数: {nonzero_chunks}')
print(f'  SCK 数据是否有声音: {"✅ 有非零" if nonzero_chunks > 0 else "❌ 全零"}')

sck.terminate()
scrcpy.terminate()
scrcpy.kill()
os.system('killall -9 scrcpy SystemAudioDump 2>/dev/null')
