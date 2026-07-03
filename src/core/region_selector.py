"""框选模式：全屏半透明遮罩 + 鼠标拖动选区。"""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, Signal, QRect, QPoint, QElapsedTimer
from PySide6.QtGui import QPainter, QColor, QPen, QGuiApplication, QCursor
from PySide6.QtWidgets import QWidget

from src.core.capture import grab_primary_screen_size, grab_primary_screen_origin

log = logging.getLogger(__name__)


class RegionSelector(QWidget):
    """全屏半透明遮罩，鼠标拖动框选区域。松开时发射 region_selected(QRect)。"""

    region_selected = Signal(QRect)
    cancelled = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setCursor(Qt.CrossCursor)

        # 覆盖主屏（多显示器目前只覆盖主屏）
        screen = QGuiApplication.primaryScreen()
        geo = screen.geometry()
        # 用物理坐标定位窗口
        self._screen_origin = grab_primary_screen_origin()
        self.setGeometry(geo)

        self._start = QPoint()
        self._end = QPoint()
        self._dragging = False
        self._timer = QElapsedTimer()
        self._timer.start()

    def start(self) -> None:
        self.show()
        self.activateWindow()
        self.setFocus()
        log.debug("RegionSelector shown %s", self.geometry())

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Escape:
            self.cancelled.emit()
            self.close()
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            self._start = e.position().toPoint()
            self._end = self._start
            self._dragging = True
            self.update()

    def mouseMoveEvent(self, e) -> None:
        if self._dragging:
            self._end = e.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() == Qt.LeftButton and self._dragging:
            self._end = e.position().toPoint()
            self._dragging = False
            rect = QRect(self._start, self._end).normalized()
            log.info("region selected: %s (logical)", rect)
            # 转换为屏幕物理坐标
            # Qt 给出的是逻辑坐标，需要乘以 DPI 缩放
            screen = QGuiApplication.primaryScreen()
            ratio = screen.devicePixelRatio()
            phys_rect = QRect(
                int(rect.x() * ratio) + self._screen_origin[0],
                int(rect.y() * ratio) + self._screen_origin[1],
                int(rect.width() * ratio),
                int(rect.height() * ratio),
            )
            log.info("region selected: %s (physical)", phys_rect)
            self.region_selected.emit(phys_rect)
            self.close()
        elif e.button() == Qt.RightButton:
            self.cancelled.emit()
            self.close()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        # 半透明深色遮罩（让用户清楚知道进入了框选模式）
        p.fillRect(self.rect(), QColor(0, 0, 0, 120))

        if self._dragging:
            rect = QRect(self._start, self._end).normalized()
            # 选中区域挖空（透明）
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            p.fillRect(rect, Qt.transparent)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)

            # 边框
            pen = QPen(QColor("#3b82f6"), 2)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRect(rect)

            # 尺寸提示
            txt = f"{rect.width()}×{rect.height()}"
            p.setPen(QColor("#ffffff"))
            font = p.font()
            font.setPointSize(10)
            p.setFont(font)
            p.drawText(rect.topLeft() + QPoint(8, -8), txt)
        else:
            # 中央提示文字
            from PySide6.QtGui import QFont
            p.setPen(QColor("#ffffff"))
            font = QFont("Microsoft YaHei", 18, QFont.Bold)
            p.setFont(font)
            p.drawText(self.rect(), Qt.AlignCenter,
                       "按住鼠标左键拖动 — 框选要翻译的区域\n按 Esc 取消")
