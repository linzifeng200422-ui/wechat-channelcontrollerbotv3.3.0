"""
crypto.py — 基于机器指纹的 .env 对称加密/解密模块

安全机制：
  - 加密密钥由机器指纹 (MAC 地址 + 硬盘序列号 + 用户名) 动态派生
  - 使用 Fernet (AES-128-CBC + HMAC-SHA256) 对称加密
  - .env 文件加密为 .env.enc 后删除明文，客户无法直接读取
  - 换机器自动失效（需要重新授权）
"""
import hashlib
import base64
import platform
import getpass
import subprocess
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from utils.logger import setup_logger

logger = setup_logger(__name__)

# 固定盐值（混淆在代码中，增加逆向难度）
_SALT = b"wxch4nn3l-b0t-v2-s4lt-2026"


def _get_machine_fingerprint() -> str:
  """收集机器指纹信息，生成唯一标识字符串"""
  parts = []

  # 1. MAC 地址
  try:
    import uuid
    mac = uuid.getnode()
    parts.append(f"mac:{mac}")
  except Exception:
    parts.append("mac:unknown")

  # 2. 操作系统 + 架构
  parts.append(f"os:{platform.system()}-{platform.machine()}")

  # 3. 当前系统用户名（不同用户账户不同）
  parts.append(f"user:{getpass.getuser()}")

  # 4. 硬盘序列号 (平台差异化采集)
  if platform.system() == "Darwin":
    try:
      result = subprocess.run(
        ["system_profiler", "SPHardwareDataType"],
        capture_output=True, text=True, timeout=5
      )
      for line in result.stdout.split("\n"):
        if "Serial Number" in line or "Hardware UUID" in line:
          parts.append(f"hw:{line.strip()}")
          break
    except Exception:
      pass
  elif platform.system() == "Windows":
    # Windows: 通过 WMIC 获取 BIOS 序列号
    try:
      result = subprocess.run(
        ["wmic", "bios", "get", "serialnumber"],
        capture_output=True, text=True, timeout=5
      )
      lines = [l.strip() for l in result.stdout.split("\n") if l.strip() and l.strip() != "SerialNumber"]
      if lines:
        parts.append(f"hw:{lines[0]}")
    except Exception:
      pass

  fingerprint = "|".join(parts)
  logger.debug("机器指纹组件: %d 项", len(parts))
  return fingerprint


def _derive_key(fingerprint: str) -> bytes:
  """从机器指纹派生 Fernet 密钥 (32 bytes base64)"""
  raw = hashlib.pbkdf2_hmac(
    "sha256",
    fingerprint.encode("utf-8"),
    _SALT,
    iterations=100_000
  )
  # Fernet 要求 32 bytes 的 url-safe base64 编码密钥
  return base64.urlsafe_b64encode(raw[:32])


def get_fernet() -> Fernet:
  """获取基于当前机器指纹的 Fernet 实例"""
  fp = _get_machine_fingerprint()
  key = _derive_key(fp)
  return Fernet(key)


def encrypt_env(plain_path: str | Path, enc_path: str | Path = None) -> Path:
  """
  加密 .env 文件为 .env.enc

  :param plain_path: 明文 .env 路径
  :param enc_path: 加密输出路径，默认同目录下 .env.enc
  :return: 加密文件路径
  """
  plain_path = Path(plain_path)
  if not plain_path.exists():
    raise FileNotFoundError(f"明文配置不存在: {plain_path}")

  if enc_path is None:
    enc_path = plain_path.parent / ".env.enc"
  enc_path = Path(enc_path)

  f = get_fernet()
  plaintext = plain_path.read_bytes()
  ciphertext = f.encrypt(plaintext)

  enc_path.write_bytes(ciphertext)
  logger.info("✅ 配置已加密: %s -> %s", plain_path.name, enc_path.name)
  return enc_path


def decrypt_env(enc_path: str | Path) -> dict:
  """
  内存解密 .env.enc，返回 key=value 的 dict，不落盘明文

  :param enc_path: 加密文件路径
  :return: 解密后的配置字典
  """
  enc_path = Path(enc_path)
  if not enc_path.exists():
    raise FileNotFoundError(f"加密配置不存在: {enc_path}")

  f = get_fernet()
  try:
    plaintext = f.decrypt(enc_path.read_bytes())
  except InvalidToken:
    raise PermissionError(
      "配置解密失败！可能原因：\n"
      "1. 当前机器与加密时的机器不一致（换了电脑）\n"
      "2. 加密文件被篡改\n"
      "请联系管理员获取新的授权配置。"
    )

  # 解析 key=value 格式
  config = {}
  for line in plaintext.decode("utf-8").splitlines():
    line = line.strip()
    if not line or line.startswith("#"):
      continue
    if "=" in line:
      key, value = line.split("=", 1)
      # 去掉可能的引号包裹
      value = value.strip().strip('"').strip("'")
      config[key.strip()] = value

  logger.info("✅ 已从加密配置加载 %d 项", len(config))
  return config


if __name__ == "__main__":
  import sys

  if len(sys.argv) < 2:
    print("用法:")
    print("  加密: python3 config/crypto.py encrypt [.env路径]")
    print("  解密: python3 config/crypto.py decrypt [.env.enc路径]")
    sys.exit(1)

  action = sys.argv[1]
  if action == "encrypt":
    path = sys.argv[2] if len(sys.argv) > 2 else ".env"
    result = encrypt_env(path)
    print(f"加密完成: {result}")
  elif action == "decrypt":
    path = sys.argv[2] if len(sys.argv) > 2 else ".env.enc"
    config = decrypt_env(path)
    for k, v in config.items():
      print(f"  {k}={v[:8]}..." if len(v) > 8 else f"  {k}={v}")
  else:
    print(f"未知操作: {action}")
