"""OCR 抽象层：OcrBox dataclass + OcrEngine ABC。"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Tuple

from PIL import Image


@dataclass
class OcrBox:
    """单个识别出的文本块。

    bbox 是 (x, y, w, h) 在屏幕绝对坐标系（物理像素）。
    """
    text: str
    bbox: Tuple[int, int, int, int]
    conf: float = 1.0

    @property
    def x(self) -> int: return self.bbox[0]
    @property
    def y(self) -> int: return self.bbox[1]
    @property
    def w(self) -> int: return self.bbox[2]
    @property
    def h(self) -> int: return self.bbox[3]


class OcrEngine(ABC):
    """OCR 引擎抽象基类。"""

    name: str = "base"

    @abstractmethod
    def recognize(self, image: Image.Image, offset: Tuple[int, int]) -> List[OcrBox]:
        """识别图像中的文字。

        Args:
            image: PIL Image (RGB)
            offset: 截图区域在屏幕上的左上角坐标 (x, y) 物理像素。
                    引擎需要把图像内坐标 + offset 得到屏幕坐标。

        Returns:
            OcrBox 列表，bbox 已转换为屏幕绝对坐标。
        """
        ...
