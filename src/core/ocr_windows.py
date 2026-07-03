"""Windows OCR 引擎：winocr (Windows.Media.Ocr)。"""
from __future__ import annotations

import logging
from typing import List, Tuple

from PIL import Image

from src.core.ocr_base import OcrEngine, OcrBox

log = logging.getLogger(__name__)


class WindowsOcrEngine(OcrEngine):
    name = "windows"

    def __init__(self, lang: str = "en") -> None:
        # winocr 接受 BCP-47 tag：en, zh-Hans-CN, zh-Hant-TW, ja, ko...
        self.lang = self._to_bcp47(lang)

    @staticmethod
    def _to_bcp47(lang: str) -> str:
        m = {
            "en": "en",
            "zh": "zh-Hans-CN",
            "zh-CN": "zh-Hans-CN",
            "zh-TW": "zh-Hant-TW",
            "ja": "ja",
            "ko": "ko",
            "fr": "fr",
            "de": "de",
            "es": "es",
            "ru": "ru",
        }
        return m.get(lang, lang)

    def recognize(self, image: Image.Image, offset: Tuple[int, int]) -> List[OcrBox]:
        import winocr
        try:
            result = winocr.recognize_pil_sync(image, lang=self.lang)
        except Exception as e:
            log.error("Windows OCR failed (lang=%s): %s", self.lang, e)
            if "Add-WindowsCapability" in str(e):
                log.error("Windows OCR 语言包未安装。请以管理员身份运行 PowerShell，执行：")
                log.error("  Add-WindowsCapability -Online -Name \"Language.OCR~~~%s~0.0.1.0\"",
                          self.lang.replace('-', ''))
            return []

        # winocr picklify 把对象转 dict
        if hasattr(result, "lines"):
            lines = result.lines
        elif isinstance(result, dict):
            lines = result.get("lines", [])
        else:
            lines = []

        ox, oy = offset
        boxes: List[OcrBox] = []
        for line in lines:
            text = line.get("text") if isinstance(line, dict) else getattr(line, "text", "")
            if not text or not text.strip():
                continue
            rect = self._get_rect(line)
            if rect is None:
                continue
            boxes.append(OcrBox(
                text=text,
                bbox=(int(rect[0]) + ox, int(rect[1]) + oy,
                      int(rect[2]), int(rect[3])),
                conf=1.0,
            ))
        log.debug("Windows OCR (lang=%s): %d boxes", self.lang, len(boxes))
        return boxes

    @staticmethod
    def _get_rect(obj):
        """从 OcrLine/OcrWord 提取 bounding_rect，返回 (x, y, w, h) 或 None。"""
        try:
            r = obj.get("bounding_rect") if isinstance(obj, dict) else obj.bounding_rect
            if isinstance(r, dict):
                return (r.get("x", 0), r.get("y", 0), r.get("width", 0), r.get("height", 0))
            return (r.x, r.y, r.width, r.height)
        except Exception:
            return None
