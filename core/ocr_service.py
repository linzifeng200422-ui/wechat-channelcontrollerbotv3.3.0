import logging
import threading
import time
import numpy as np

logger = logging.getLogger(__name__)

class OCRService:
    """
    全局共享的 EasyOCR 服务。
    
    单例模式，避免多个模块（listener, responder, 主程序退出检测）
    各自初始化一份 EasyOCR 导致内存占用过大（3xA > 1.5GB）。
    """
    _instance = None

    def __init__(self):
        self._reader = None
        self._is_loading = False
        self._ocr_lock = threading.Lock()  # 防止多线程同时调用 readtext 导致内存撕裂
    
    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def get_reader(self):
        """懒加载获取 EasyOCR reader，确保全局唯一"""
        if self._reader is None:
            if not self._is_loading:
                self._is_loading = True
                logger.info("初始化全局 EasyOCR 模型（仅首次需 ~2 秒）...")
                import easyocr
                self._reader = easyocr.Reader(['ch_sim'], gpu=False, verbose=False)
                logger.info("全局 EasyOCR 初始化完成")
                self._is_loading = False
            else:
                # 如果其他线程正在加载，等它加载完
                while self._reader is None:
                    time.sleep(0.1)
        return self._reader

    def scan_region(self, img, y_start_ratio=0.0, y_end_ratio=1.0, conf_threshold=0.3):
        """
        截取指定比例高度的区域进行局部 OCR 扫描。
        
        Args:
            img: PIL Image 或 numpy array (全屏截图)
            y_start_ratio: 裁剪起点的屏高比例 (0.0 到 1.0)
            y_end_ratio: 裁剪终点的屏高比例 (0.0 到 1.0)
            conf_threshold: 过滤置信度过低的结果
            
        Returns:
            list: [(text, conf, cx, cy, bbox), ...] 返回的中心坐标是相对全屏的绝对坐标
        """
        if img is None:
            return []
            
        reader = self.get_reader()
        arr = np.array(img) if not isinstance(img, np.ndarray) else img
        h, w = arr.shape[:2]
        
        y_start = int(h * y_start_ratio)
        y_end = int(h * y_end_ratio)
        cropped = arr[y_start:y_end, :, :]
        
        with self._ocr_lock:
            results = reader.readtext(cropped)
        
        parsed = []
        for (bbox, text, conf) in results:
            if conf < conf_threshold:
                continue
            text = text.strip()
            if not text:
                continue
                
            xs = [p[0] for p in bbox]
            ys = [p[1] for p in bbox]
            # 换算回全屏的绝对坐标
            cx = int((min(xs) + max(xs)) / 2)
            cy = int((min(ys) + max(ys)) / 2) + y_start
            
            # 顺便把 bbox 也换算回全屏绝对坐标，方便调用方使用
            abs_bbox = [[p[0], p[1] + y_start] for p in bbox]
            
            parsed.append((text, conf, cx, cy, abs_bbox))
            
        return parsed

    def find_keyword_center(self, img, keywords: list, y_start_ratio=0.5, y_end_ratio=1.0, conf_threshold=0.3):
        """
        在指定区域中查找关键词，并返回中心坐标，常用于查找按钮。
        匹配任意一个关键字即返回。
        
        Returns:
            tuple: (x, y) 全屏绝对坐标，未找到返回 None
        """
        results = self.scan_region(img, y_start_ratio, y_end_ratio, conf_threshold)
        for (text, conf, cx, cy, bbox) in results:
            if any(kw in text for kw in keywords):
                return (cx, cy)
        return None

    def readtext_safe(self, img_array):
        """线程安全的 readtext 调用，供需要自定义裁剪的调用方使用（如 listener 弹幕扫描）"""
        reader = self.get_reader()
        with self._ocr_lock:
            return reader.readtext(img_array)
