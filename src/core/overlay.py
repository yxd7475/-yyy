"""透明覆盖窗口：透明置顶 + 鼠标穿透 + 在 OcrBox 旁边绘制气泡译文。"""
from __future__ import annotations

import ctypes
import html
import logging
from typing import List, Tuple

from PySide6.QtCore import Qt, QRect, QPoint
from PySide6.QtGui import (QPainter, QColor, QFont, QPen, QGuiApplication,
                            QTextDocument)
from PySide6.QtWidgets import QWidget

from src.core.ocr_base import OcrBox

log = logging.getLogger(__name__)


# Windows API 常量
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOL_WINDOW = 0x00000080


BORDER_COLOR = "#3b82f6"
SHADOW_COLOR = QColor(0, 0, 0, 220)
LABEL_FG = "#9ca3ff"   # 标签颜色（淡蓝紫）
ORIG_FG = "#e5e7eb"    # 原文颜色（浅灰白）
TRANS_FG = "#ffffff"   # 译文颜色（纯白）


def set_click_through(hwnd: int) -> None:
    """让 Windows 顶层窗口鼠标穿透。"""
    try:
        user32 = ctypes.windll.user32
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE,
                              style | WS_EX_LAYERED | WS_EX_TRANSPARENT)
    except Exception as e:
        log.warning("set_click_through failed: %s", e)


class OverlayWindow(QWidget):
    """透明置顶覆盖窗口，在原文旁边绘制气泡译文。"""

    def __init__(self, config, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.NoFocus)

        self._items: List[Tuple[OcrBox, str]] = []
        self._hwnd: int = 0

    def set_items(self, items: List[Tuple[OcrBox, str]]) -> None:
        self._items = items
        self.update()

    def show_fullscreen(self) -> None:
        """覆盖主屏。"""
        screen = QGuiApplication.primaryScreen()
        geo = screen.geometry()
        self.setGeometry(geo)
        self.show()
        self._hwnd = int(self.winId())
        set_click_through(self._hwnd)
        log.info("overlay shown at %s, hwnd=%d", self.geometry(), self._hwnd)

    def _build_doc(self, original: str, translation: str,
                   font: QFont, max_w: int, show_original: bool,
                   shadow: bool = False) -> QTextDocument:
        """构建富文本文档：标签淡色，原文浅灰，译文纯白。

        shadow=True 时全部用黑色（绘制阴影用）。
        """
        font_px = font.pixelSize()
        label_px = max(10, font_px - 2)
        if shadow:
            label_color = text_color = "#000000"
        else:
            label_color = LABEL_FG
            text_color = TRANS_FG
            orig_color = ORIG_FG
        parts = []
        if show_original and original:
            parts.append(
                f'<div style="color:{label_color};font-size:{label_px}px">原文</div>'
            )
            color = "#000000" if shadow else orig_color
            parts.append(
                f'<div style="color:{color};font-size:{font_px}px;margin-top:2px">'
                f'{html.escape(original)}</div>'
            )
            parts.append(
                f'<div style="color:{label_color};font-size:{label_px}px;margin-top:8px">译文</div>'
            )
            parts.append(
                f'<div style="color:{text_color};font-size:{font_px}px;margin-top:2px">'
                f'{html.escape(translation)}</div>'
            )
        else:
            parts.append(
                f'<div style="color:{text_color};font-size:{font_px}px">'
                f'{html.escape(translation)}</div>'
            )
        doc = QTextDocument()
        doc.setDefaultFont(font)
        doc.setDocumentMargin(0)
        doc.setHtml(''.join(parts))
        doc.setTextWidth(max_w)
        return doc

    def paintEvent(self, _e) -> None:
        if not self._items:
            return

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        bg = QColor(self.config.overlay_bg)
        bg.setAlpha(self.config.overlay_alpha)
        border = QColor(BORDER_COLOR)
        pad = self.config.overlay_pad
        show_original = self.config.bubble_show_original

        # HiDPI: box.bbox 是物理像素，widget 是逻辑坐标
        ratio = self.devicePixelRatio()
        wx, wy = self.x(), self.y()
        screen_w = self.width()
        screen_h = self.height()

        for box, translation in self._items:
            if not translation:
                continue
            # bbox 物理坐标 → widget 内逻辑坐标
            x = int(box.x / ratio) - wx
            y = int(box.y / ratio) - wy
            w = int(box.w / ratio)
            h = int(box.h / ratio)

            # 字体大小：固定配置值，气泡太高则自动缩小
            font_px = self.config.overlay_font_size
            font = QFont()
            font.setPixelSize(font_px)
            font.setFamily("Microsoft YaHei")

            # 最大气泡宽度：屏幕宽度的 60%，但不超过 600
            max_bubble_w = min(int(screen_w * 0.6), 600)
            # 最大气泡高度：屏幕高度的 85%
            max_bubble_h = int(screen_h * 0.85)
            max_text_w = max_bubble_w - pad * 2

            # 构建富文本文档
            doc = self._build_doc(box.text, translation, font,
                                   max_text_w, show_original)
            bubble_h = int(doc.size().height()) + pad * 2
            bubble_w = min(int(doc.idealWidth()) + pad * 2, max_bubble_w)

            # 气泡高度超过屏幕 85% 时缩小字体重新计算
            while bubble_h > max_bubble_h and font_px > 8:
                font_px -= 2
                font.setPixelSize(font_px)
                doc = self._build_doc(box.text, translation, font,
                                       max_text_w, show_original)
                bubble_h = int(doc.size().height()) + pad * 2
                bubble_w = min(int(doc.idealWidth()) + pad * 2, max_bubble_w)

            # 阴影版本
            shadow_doc = self._build_doc(box.text, translation, font,
                                          max_text_w, show_original, shadow=True)

            # 选择气泡位置：右侧 > 左侧 > 下方 > 上方 > 居中
            gap = 8
            bx, by = self._pick_bubble_position(
                x, y, w, h, bubble_w, bubble_h,
                screen_w, screen_h, gap
            )

            bubble_rect = QRect(bx, by, bubble_w, bubble_h)
            self._draw_bubble(p, bubble_rect, bg, border, pad, doc, shadow_doc)

    def _pick_bubble_position(self, x: int, y: int, w: int, h: int,
                              bubble_w: int, bubble_h: int,
                              screen_w: int, screen_h: int,
                              gap: int) -> tuple:
        """选择气泡位置：右侧 > 左侧 > 下方 > 上方 > 居中。

        返回 (bx, by)。
        """
        # 候选位置列表：(bx, by, priority)
        # priority: 0=右, 1=左, 2=下, 3=上, 4=居中
        candidates = []

        # 右侧：垂直与原文顶部对齐
        if x + w + gap + bubble_w <= screen_w:
            candidates.append((x + w + gap, y, 0))
        # 左侧
        if x - gap - bubble_w >= 0:
            candidates.append((x - bubble_w - gap, y, 1))
        # 下方
        if y + h + gap + bubble_h <= screen_h:
            bx_below = max(gap, min(x, screen_w - bubble_w - gap))
            candidates.append((bx_below, y + h + gap, 2))
        # 上方
        if y - gap - bubble_h >= 0:
            bx_above = max(gap, min(x, screen_w - bubble_w - gap))
            candidates.append((bx_above, y - bubble_h - gap, 3))

        if candidates:
            candidates.sort(key=lambda c: c[2])
            bx, by, _ = candidates[0]
            # 垂直夹紧：避免气泡溢出屏幕
            by = max(gap, min(by, screen_h - bubble_h - gap))
            return bx, by

        # 都放不下（原文太大或气泡太大）：居中显示
        bx = max(gap, (screen_w - bubble_w) // 2)
        by = max(gap, (screen_h - bubble_h) // 2)
        return bx, by

    def _draw_bubble(self, p: QPainter, rect: QRect, bg: QColor,
                     border: QColor, pad: int, doc: QTextDocument,
                     shadow_doc: QTextDocument) -> None:
        # 1. 背景
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(rect, 8, 8)
        # 2. 边框
        pen = QPen(border, 1)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect, 8, 8)
        # 3. 文字阴影（向右下偏移 1px）
        p.save()
        p.translate(rect.x() + pad + 1, rect.y() + pad + 1)
        p.setClipRect(QRect(0, 0, rect.width() - pad * 2, rect.height() - pad * 2))
        shadow_doc.drawContents(p)
        p.restore()
        # 4. 主文字
        p.save()
        p.translate(rect.x() + pad, rect.y() + pad)
        p.setClipRect(QRect(0, 0, rect.width() - pad * 2, rect.height() - pad * 2))
        doc.drawContents(p)
        p.restore()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(e)
