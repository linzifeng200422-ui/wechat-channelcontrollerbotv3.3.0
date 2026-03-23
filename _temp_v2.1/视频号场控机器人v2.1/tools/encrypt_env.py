#!/usr/bin/env python3
"""
encrypt_env.py — 交付前加密 .env 的打包工具

使用方式:
  python3 tools/encrypt_env.py              # 加密 .env → .env.enc
  python3 tools/encrypt_env.py --verify     # 验证 .env.enc 可解密
  python3 tools/encrypt_env.py --delete-plain  # 加密后删除明文 .env

注意: 必须在目标客户的机器上运行，因为加密密钥基于机器指纹。
"""
import sys
from pathlib import Path

# 确保能 import 项目模块
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.crypto import encrypt_env, decrypt_env


def main():
  project_root = Path(__file__).resolve().parent.parent
  env_path = project_root / ".env"
  enc_path = project_root / ".env.enc"

  delete_plain = "--delete-plain" in sys.argv
  verify_only = "--verify" in sys.argv

  if verify_only:
    print("🔍 验证加密配置...")
    try:
      config = decrypt_env(enc_path)
      print(f"✅ 解密成功，共 {len(config)} 项配置：")
      for k, v in config.items():
        # 敏感字段脱敏显示
        if "key" in k.lower() or "secret" in k.lower():
          display = v[:6] + "***" if len(v) > 6 else "***"
        else:
          display = v
        print(f"  {k} = {display}")
    except PermissionError as e:
      print(f"❌ {e}")
      sys.exit(1)
    return

  if not env_path.exists():
    print(f"❌ 未找到 .env 文件: {env_path}")
    sys.exit(1)

  print(f"🔐 正在加密 {env_path.name}...")
  result = encrypt_env(env_path, enc_path)
  print(f"✅ 加密完成: {result}")

  if delete_plain:
    env_path.unlink()
    print(f"🗑️ 已删除明文 {env_path.name}")
  else:
    print(f"⚠️  明文 {env_path.name} 仍保留，交付前请手动删除或加 --delete-plain 参数")

  # 自动验证
  print("\n🔍 自动验证解密...")
  try:
    config = decrypt_env(enc_path)
    print(f"✅ 验证通过，{len(config)} 项配置可正常解密")
  except Exception as e:
    print(f"❌ 验证失败: {e}")
    sys.exit(1)


if __name__ == "__main__":
  main()
