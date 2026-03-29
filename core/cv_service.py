import os
import cv2
import numpy as np

class CVService:
    """视觉服务引擎：剥离出底层纯图像操作逻辑，提升主干代码响应并脱离文字OCR。"""
    
    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        # 预加载并编译 OpenCV 推荐气泡匹配模板（支持多尺度分辨率）
        self._cv_templates = []
        template_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arrow_template.png")
        if os.path.exists(template_path):
            tmpl_gray = cv2.imread(template_path, cv2.IMREAD_GRAYSCALE)
            if tmpl_gray is not None:
                th, tw = tmpl_gray.shape
                # 生成 10 级多尺度梯度 (0.5x ~ 5.0x) 等差涵盖
                # v3.0.0: 减少到 5 级尺度，节省 50% 计算量
                scales = np.linspace(0.5, 5.0, 5)
                for s in scales:
                    resized = cv2.resize(tmpl_gray, (int(tw * s), int(th * s)))
                    self._cv_templates.append((s, resized))
        
    def find_quick_reply_bubble(self, img_pil) -> tuple | None:
        """
        无极多尺度气泡捕捉
        返回匹配到的中心绝对坐标 (x, y) 或是 None
        """
        if not self._cv_templates or img_pil is None:
            return None
            
        try:
            cv_img_color = np.array(img_pil)
            cv_img = cv2.cvtColor(cv_img_color, cv2.COLOR_RGB2GRAY)
            h, w = cv_img.shape
            
            # 为了性能和避免干扰，只扫屏幕下半部分 (节省 50% 算力)
            bottom_half = cv_img[int(h*0.5):h, :]
            bh, bw = bottom_half.shape
            
            best_val = 0
            best_loc = (0, 0)
            best_tw, best_th = 0, 0
            
            # 密集遍历标尺执行 cv2.matchTemplate
            for (s, tmpl) in self._cv_templates:
                rh, rw = tmpl.shape
                if rh > bh or rw > bw:
                    continue
                res = cv2.matchTemplate(bottom_half, tmpl, cv2.TM_CCOEFF_NORMED)
                _, max_val, _, max_loc = cv2.minMaxLoc(res)
                
                if max_val > best_val:
                    best_val = max_val
                    best_loc = max_loc
                    best_tw, best_th = rw, rh

            # v3.0.0: 匹配阈值从 0.5 降到 0.45，提高气泡检出率
            if best_val >= 0.45:
                actual_x = best_loc[0] + best_tw // 2
                actual_y = int(h * 0.5) + best_loc[1] + best_th // 2
                return (actual_x, actual_y)
                
        except Exception:
            pass
            
        return None

    def verify_sent_diff(self, img_before, img_after) -> bool:
        """
        发信 0 延迟差分验证 (双图差分与颜色提纯)
        使用 absdiff 取跳变，inRange 提纯微信绿，求交集定论发送是否成功。
        不需要解析文字。
        """
        if img_before is None or img_after is None:
            return False
            
        try:
            arr1 = np.array(img_before)
            arr2 = np.array(img_after)
            
            if arr1.shape != arr2.shape:
                return False

            # 只取屏幕中下部 40% ~ 90% 区域（弹幕升区）
            h = arr1.shape[0]
            y_start = int(h * 0.4)
            y_end = int(h * 0.9)
            
            crop1 = arr1[y_start:y_end, :]
            crop2 = arr2[y_start:y_end, :]
            
            # [底层] cv2.absdiff 提取高亮跳变物理区域
            diff = cv2.absdiff(crop1, crop2)
            diff_gray = cv2.cvtColor(diff, cv2.COLOR_RGB2GRAY)
            _, diff_mask = cv2.threshold(diff_gray, 30, 255, cv2.THRESH_BINARY)
            
            # [底层] cv2.inRange 强制提取微信专属绿色章 (HSL 绿)
            hsv2 = cv2.cvtColor(crop2, cv2.COLOR_RGB2HSV)
            # 微信绿的 HSV 大致范围
            lower_green = np.array([35, 80, 80])
            upper_green = np.array([85, 255, 255])
            green_mask = cv2.inRange(hsv2, lower_green, upper_green)
            
            # [底层] Bitwise_AND 对撞重叠交集
            overlap = cv2.bitwise_and(diff_mask, green_mask)
            
            # [If] 重叠区内存在跳变绿色矩形吗?
            contours, _ = cv2.findContours(overlap, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            # v3.0.0: 根据屏幕分辨率动态计算面积阈值（基准 1080p）
            scale = arr2.shape[1] / 1080.0
            min_area = int(15 * scale * scale)
            max_area = int(150 * scale * scale)
            for c in contours:
                x, y, w, h_box = cv2.boundingRect(c)
                area = w * h_box
                if min_area <= area <= max_area:
                    return True
                    
            return False
        except Exception:
            return False
