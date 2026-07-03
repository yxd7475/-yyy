"""RapidOCR 引擎：基于 PaddleOCR 的 ONNX 版本。中文识别最好。"""
from __future__ import annotations

import logging
from typing import List, Tuple

from PIL import Image
import numpy as np

from src.core.ocr_base import OcrEngine, OcrBox

log = logging.getLogger(__name__)


class RapidOcrEngine(OcrEngine):
    name = "rapid"

    def __init__(self, lang: str = "en") -> None:
        # RapidOCR 默认中英文混合模型
        self.lang = lang
        self._engine = None  # 懒加载

    def _ensure_engine(self):
        if self._engine is None:
            log.info("Loading RapidOCR engine (首次加载约 3 秒)...")
            from rapidocr_onnxruntime import RapidOCR
            # 限制输入图像最大边长，加速 OCR（默认 960，缩小到 600 提速 ~40%）
            try:
                self._engine = RapidOCR(**{"det.max_side_len": 600})
            except Exception:
                self._engine = RapidOCR()
            log.info("RapidOCR engine loaded")
        return self._engine

    def recognize(self, image: Image.Image, offset: Tuple[int, int]) -> List[OcrBox]:
        engine = self._ensure_engine()
        # RapidOCR 接受 ndarray / path / bytes
        arr = np.array(image.convert("RGB"))
        try:
            result, _elapse = engine(arr)
        except Exception as e:
            log.error("RapidOCR failed: %s", e)
            return []

        if not result:
            return []

        ox, oy = offset
        boxes: List[OcrBox] = []
        for item in result:
            # item = [box_4_points, text, score]
            if len(item) < 3:
                continue
            pts, text, score = item[0], item[1], item[2]
            if not text or not text.strip():
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            x = int(min(xs)) + ox
            y = int(min(ys)) + oy
            w = int(max(xs) - min(xs))
            h = int(max(ys) - min(ys))
            boxes.append(OcrBox(text=text, bbox=(x, y, w, h), conf=float(score)))
        log.debug("RapidOCR: %d boxes", len(boxes))
        return boxes
