from config.settings import AppConfig
from core.responder import Responder

class MockADB:
    is_physical_device = True
    device = "mock"

try:
    cfg = AppConfig.from_env()
    adb = MockADB()
    r = Responder(app_config=cfg, adb=adb)
    print("Responder instantiated successfully!")
except Exception as e:
    import traceback
    traceback.print_exc()
