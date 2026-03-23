"""
screen_share.py — 极简屏幕共享服务
客户在 Windows 上运行此脚本，同局域网内浏览器访问即可看到屏幕
依赖：pip install Pillow
用法：python screen_share.py
"""
import io
import http.server
import threading
from PIL import ImageGrab

PORT = 9999
HTML = b"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Screen Share</title>
<style>body{margin:0;background:#000;display:flex;justify-content:center;align-items:center;height:100vh}
img{max-width:100%;max-height:100vh}</style></head>
<body><img id="s"><script>
const img=document.getElementById('s');
function refresh(){img.src='/shot?t='+Date.now()}
img.onload=()=>setTimeout(refresh,500);
img.onerror=()=>setTimeout(refresh,2000);
refresh();
</script></body></html>"""

class Handler(http.server.BaseHTTPRequestHandler):
  def do_GET(self):
    if self.path.startswith('/shot'):
      # 截屏并返回 JPEG
      try:
        img = ImageGrab.grab()
        buf = io.BytesIO()
        img.save(buf, 'JPEG', quality=60)
        data = buf.getvalue()
        self.send_response(200)
        self.send_header('Content-Type', 'image/jpeg')
        self.send_header('Content-Length', len(data))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(data)
      except Exception as e:
        self.send_response(500)
        self.end_headers()
        self.wfile.write(str(e).encode())
    else:
      self.send_response(200)
      self.send_header('Content-Type', 'text/html')
      self.end_headers()
      self.wfile.write(HTML)

  def log_message(self, format, *args):
    pass  # 静默日志

if __name__ == '__main__':
  import socket
  # 获取本机局域网 IP
  s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
  try:
    s.connect(('8.8.8.8', 80))
    ip = s.getsockname()[0]
  except Exception:
    ip = '127.0.0.1'
  finally:
    s.close()

  print(f'屏幕共享已启动！')
  print(f'同局域网设备打开浏览器访问: http://{ip}:{PORT}')
  print(f'按 Ctrl+C 停止')

  server = http.server.HTTPServer(('0.0.0.0', PORT), Handler)
  server.serve_forever()
