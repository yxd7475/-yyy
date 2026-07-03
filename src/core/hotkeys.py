"""全局热键管理：keyboard 库捕获 → Qt 信号派发到主线程。"""
from __future__ import annotations

import logging
from typing import Callable

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)


class HotkeyManager(QObject):
    """注册全局热键，触发时通过 Qt 信号通知主线程。"""

    triggered_select = Signal()
    triggered_close = Signal()

    # 悬停模式：Ctrl+Shift 按下/松开
    hover_pressed = Signal()
    hover_released = Signal()

    def __init__(self, config) -> None:
        super().__init__()
        self.config = config
        self._started = False
        self._suppress_hover_release = False

    def start(self) -> None:
        if self._started:
            return
        import keyboard
        self._kb = keyboard
        try:
            self._register()
            self._started = True
            log.info("HotkeyManager started")
        except Exception as e:
            log.error("Failed to register hotkeys: %s", e)
            log.error("可能需要以管理员身份运行。")

    def reload(self) -> None:
        """设置面板保存后：先停再启以重读 config。"""
        if not self._started:
            return self.start()
        try:
            self._kb.unhook_all()
        except Exception as e:
            log.warning("unhook_all failed during reload: %s", e)
        self._started = False
        try:
            self.start()
            log.info("HotkeyManager reloaded")
        except Exception as e:
            log.error("HotkeyManager reload failed: %s", e)

    def _register(self) -> None:
        kb = self._kb
        kb.add_hotkey(self.config.hotkey_select, self._on_select, suppress=False, trigger_on_release=True)
        # Esc 改由 controller 的 KeyboardMonitor (WH_KEYBOARD_LL) 处理：
        # keyboard 库的钩子长时间运行会被 Windows 静默卸载，导致按 Esc 没反应。
        # KeyboardMonitor 与 MouseDragMonitor 同模式，主线程安装+Qt 事件循环泵消息，稳定。

        # Ctrl+Shift 悬停模式：监听 modifier 按下/松开
        # 用 low-level hook 监听单独的 ctrl 和 shift 按下
        kb.on_press_key("ctrl", self._maybe_hover_press)
        kb.on_release_key("ctrl", self._maybe_hover_release)
        kb.on_press_key("shift", self._maybe_hover_press)
        kb.on_release_key("shift", self._maybe_hover_release)

    def _on_select(self) -> None:
        log.debug("hotkey: select")
        self.triggered_select.emit()

    def _on_close(self) -> None:
        log.info("hotkey: close (Esc pressed)")
        self.triggered_close.emit()

    def _maybe_hover_press(self, _event) -> None:
        import keyboard
        if keyboard.is_pressed("ctrl") and keyboard.is_pressed("shift"):
            if not self._suppress_hover_release:
                self.hover_pressed.emit()
            self._suppress_hover_release = True

    def _maybe_hover_release(self, _event) -> None:
        import keyboard
        if not (keyboard.is_pressed("ctrl") and keyboard.is_pressed("shift")):
            if self._suppress_hover_release:
                self.hover_released.emit()
                self._suppress_hover_release = False

    def stop(self) -> None:
        if not self._started:
            return
        try:
            self._kb.unhook_all()
        except Exception:
            pass
        self._started = False
