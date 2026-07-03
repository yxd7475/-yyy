"""系统托盘 + 主控制器：信号路由。"""
from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import QObject, Signal, Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QPixmap, QPainter, QColor, QFont, QPainterPath
from PySide6.QtWidgets import QSystemTrayIcon, QMenu, QApplication

from src.core.hotkeys import HotkeyManager

log = logging.getLogger(__name__)


def make_tray_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#3b82f6"))
    p.setPen(Qt.NoPen)
    path = QPainterPath()
    path.addRoundedRect(4, 4, 56, 56, 14, 14)
    p.drawPath(path)
    p.setPen(QColor("#ffffff"))
    p.setFont(QFont("Microsoft YaHei", 28, QFont.Bold))
    p.drawText(pix.rect(), Qt.AlignCenter, "玻")
    p.end()
    return QIcon(pix)


class TrayController(QObject):
    """托盘 + 信号路由。"""

    request_select = Signal()
    request_close_overlay = Signal()
    request_settings = Signal()
    request_quit = Signal()
    toggle_auto_hover = Signal(bool)
    toggle_mode = Signal()  # 双击托盘切换 auto/manual 模式

    # 悬停模式信号
    hover_pressed = Signal()
    hover_released = Signal()

    def __init__(self, config) -> None:
        super().__init__()
        self.config = config
        self.tray: Optional[QSystemTrayIcon] = None
        self.hotkey_mgr: Optional[HotkeyManager] = None

    def start(self, app: QApplication) -> None:
        self.tray = QSystemTrayIcon(make_tray_icon(), parent=self)
        self.tray.setToolTip("Glass Translator · 透明翻译")

        menu = QMenu()
        act_select = QAction("框选翻译 (Ctrl+Alt+T)", menu)
        act_select.triggered.connect(self.request_select.emit)
        menu.addAction(act_select)

        act_close = QAction("关闭覆盖 (Esc)", menu)
        act_close.triggered.connect(self.request_close_overlay.emit)
        menu.addAction(act_close)

        menu.addSeparator()

        # 模式切换：自动 / 手动（按 Ctrl 触发）
        self._act_mode_auto = QAction("模式: 自动（鼠标静止自动翻译）", menu)
        self._act_mode_auto.setCheckable(True)
        self._act_mode_auto.setChecked(self.config.trigger_mode == "auto")
        self._act_mode_auto.toggled.connect(self._on_mode_toggled)
        menu.addAction(self._act_mode_auto)

        act_toggle_mode = QAction("双击托盘切换模式", menu)
        act_toggle_mode.triggered.connect(self.toggle_mode.emit)
        menu.addAction(act_toggle_mode)

        menu.addSeparator()

        act_settings = QAction("设置...", menu)
        act_settings.triggered.connect(self.request_settings.emit)
        menu.addAction(act_settings)

        act_quit = QAction("退出", menu)
        act_quit.triggered.connect(self.request_quit.emit)
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_activated)
        self.tray.show()

        # 启动全局热键
        self.hotkey_mgr = HotkeyManager(self.config)
        self.hotkey_mgr.triggered_select.connect(self.request_select.emit)
        self.hotkey_mgr.triggered_close.connect(self.request_close_overlay.emit)
        self.hotkey_mgr.hover_pressed.connect(self.hover_pressed.emit)
        self.hotkey_mgr.hover_released.connect(self.hover_released.emit)
        # 延迟启动避免阻塞
        QTimer.singleShot(100, self.hotkey_mgr.start)

    def _on_activated(self, reason) -> None:
        # 左键单击 → 框选翻译
        if reason == QSystemTrayIcon.Trigger:
            self.request_select.emit()
        # 双击 → 切换 auto/manual 模式
        elif reason == QSystemTrayIcon.DoubleClick:
            self.toggle_mode.emit()

    def _on_mode_toggled(self, checked: bool) -> None:
        self.config.trigger_mode = "auto" if checked else "manual"
        try:
            self.config.save()
        except Exception:
            pass
        log.info("trigger_mode → %s", self.config.trigger_mode)

    def sync_mode_action(self, mode: str) -> None:
        act = getattr(self, "_act_mode_auto", None)
        if act is not None:
            act.setChecked(mode == "auto")

    def stop(self) -> None:
        if self.hotkey_mgr:
            self.hotkey_mgr.stop()
        if self.tray:
            self.tray.hide()

    def show_message(self, title: str, body: str,
                     msecs: int = 8000) -> None:
        """弹托盘气泡提示。"""
        if self.tray is None:
            return
        try:
            self.tray.showMessage(
                title, body,
                QSystemTrayIcon.Information,
                msecs,
            )
        except Exception as e:
            log.warning("tray showMessage failed: %s", e)

    def reload_hotkeys(self) -> None:
        if self.hotkey_mgr:
            self.hotkey_mgr.reload()
