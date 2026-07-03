"""OCR 引擎工厂：按配置选择。"""
from __future__ import annotations

import logging

from src.core.ocr_base import OcrEngine

log = logging.getLogger(__name__)


def create_engine(ocr_engine: str, lang: str) -> OcrEngine:
    """根据 config.ocr_engine 创建引擎。

    Args:
        ocr_engine: "windows" | "rapid"
        lang: 源语言 (en, zh-CN, ja, ...)
    """
    name = (ocr_engine or "windows").lower()
    if name == "windows":
        from src.core.ocr_windows import WindowsOcrEngine
        return WindowsOcrEngine(lang=lang)
    if name == "rapid":
        from src.core.ocr_rapid import RapidOcrEngine
        return RapidOcrEngine(lang=lang)
    raise ValueError(f"Unknown OCR engine: {ocr_engine}")
