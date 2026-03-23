import socketio
import time

sio = socketio.Client()

@sio.event
def connect():
    print("Connected to server, waiting for logs for 15s...")

@sio.on('log')
def on_log(data):
    print(f"[{data.get('type')}] {data.get('time')} - {data.get('msg')}")

@sio.on('asr')
def on_asr(data):
    print(f"[ASR] {data.get('time')} - {data.get('text')}")

@sio.on('reply_sent')
def on_reply_sent(data):
    print(f"[REPLY] {data.get('time')} - {data.get('reply')}")

sio.connect('http://127.0.0.1:8080')
time.sleep(15)
sio.disconnect()
