"""翻译前的区域预览边框：在鼠标周围画一个蓝色矩形让用户看清会翻哪块。"""
from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import Qt, QRect, QTimer
from PySide6.QtGui import QPainter, QColor, QPen, QGuiApplication
from PySide6.QtWidgets import QWidget

log = logging.getLogger(__name__)


class PreviewBorder(QWidget):
    """透明置顶 + 鼠标穿透 + 边框，覆盖指定物理屏幕区域。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.NoFocus)
        self._rect: Optional[QRect] = None
        self._color = "#3b82f6"  # 默认蓝色

    def show_at(self, screen_geo, ratio: float, x: int, y: int, w: int, h: int,
                color: str = None) -> None:
        """以物理像素坐标显示边框。screen_geo 是该屏幕的逻辑 geometry。"""
        # 物理坐标 → 该屏幕内逻辑坐标 → Qt 全局逻辑坐标
        local_x = (x - int(screen_geo.x() * ratio)) / ratio + screen_geo.x()
        local_y = (y - int(screen_geo.y() * ratio)) / ratio + screen_geo.y()
        local_w = w / ratio
        local_h = h / ratio
        # 设置窗口位置覆盖整个屏幕，再在内部画边框
        self.setGeometry(screen_geo)
        self._local_rect = QRect(int(local_x), int(local_y), int(local_w), int(local_h))
        if color:
            self._color = color
        self.show()
        self.raise_()

    def paintEvent(self, _e) -> None:
        if not hasattr(self, "_local_rect") or self._local_rect is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        # 半透明填充
        fill = QColor(self._color)
        fill.setAlpha(40)
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawRect(self._local_rect)
        # 实线边框
        pen = QPen(QColor(self._color), 2)
        pen.setStyle(Qt.SolidLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRect(self._local_rect)
