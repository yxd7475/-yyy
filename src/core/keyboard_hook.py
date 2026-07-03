"""全局键盘监听器：WH_KEYBOARD_LL。

监听 Esc 键，替代 keyboard 库的 add_hotkey('esc', ...)。
keyboard 库在独立线程运行消息泵，长时间运行会被 Windows 静默卸载钩子，
导致按 Esc 没反应。

本模块与 MouseDragMonitor 同模式：在 Qt 主线程安装钩子，依赖 Qt 的事件
循环泵消息。MouseDragMonitor 已验证此模式可长时间稳定运行。

只在 overlay 显示时启用监听（set_enabled(True)），避免无意义地拦截 Esc。
"""
from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)


WH_KEYBOARD_LL = 13
HC_ACTION = 0
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104

VK_ESCAPE = 0x1B


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vk_code", wintypes.DWORD),
        ("scan_code", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


# LRESULT CALLBACK LowLevelKeyboardProc(int nCode, WPARAM wParam, LPARAM lParam)
# 64 位 Windows: WPARAM / LPARAM 都是 8 字节，用 c_size_t 接收
HOOKPROC = ctypes.WINFUNCTYPE(
    ctypes.c_long,    # LRESULT
    ctypes.c_int,     # nCode
    ctypes.c_size_t,  # WPARAM
    ctypes.c_size_t,  # LPARAM
)


class KeyboardMonitor(QObject):
    """全局键盘监听器。

    Esc 按下 → emit esc_pressed()。
    通过 set_enabled 控制：overlay 显示时启用，关闭后禁用。
    钩子始终安装，禁用时回调跳过处理（不影响事件传播）。
    """

    esc_pressed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._hook = None
        self._hook_proc = None  # 必须保活，否则 GC 后钩子崩溃
        self._enabled = False  # overlay 显示时启用

    def start(self) -> None:
        if self._hook is not None:
            return
        user32 = ctypes.windll.user32
        # 显式设置 argtypes/restype，避免 64 位指针被截断为 32 位
        user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int,     # idHook
            HOOKPROC,         # lpfn
            ctypes.c_void_p,  # hMod
            ctypes.c_uint,    # dwThreadId
        ]
        user32.SetWindowsHookExW.restype = ctypes.c_void_p  # HHOOK
        user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        user32.UnhookWindowsHookEx.restype = ctypes.c_int
        user32.CallNextHookEx.argtypes = [
            ctypes.c_void_p,  # HHOOK
            ctypes.c_int,     # nCode
            ctypes.c_size_t,  # WPARAM
            ctypes.c_size_t,  # LPARAM
        ]
        user32.CallNextHookEx.restype = ctypes.c_long  # LRESULT

        self._hook_proc = HOOKPROC(self._low_level_keyboard_handler)
        self._hook = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, self._hook_proc, None, 0
        )
        if self._hook:
            log.info("KeyboardMonitor started (listening for Esc)")
        else:
            err = ctypes.get_last_error()
            log.error("SetWindowsHookExW failed: %d", err)

    def stop(self) -> None:
        if self._hook is None:
            return
        user32 = ctypes.windll.user32
        user32.UnhookWindowsHookEx(self._hook)
        self._hook = None
        self._hook_proc = None
        log.info("KeyboardMonitor stopped")

    def set_enabled(self, enabled: bool) -> None:
        """overlay 显示时启用，关闭后禁用。禁用时回调跳过处理。"""
        self._enabled = enabled

    def _low_level_keyboard_handler(self, nCode, wParam, lParam):
        if nCode == HC_ACTION and self._enabled and lParam:
            try:
                info = KBDLLHOOKSTRUCT.from_address(lParam)
                # 只在 KEYDOWN（非 KEYUP）且是 Esc 时触发
                if wParam in (WM_KEYDOWN, WM_SYSKEYDOWN) and info.vk_code == VK_ESCAPE:
                    # 跨线程发到 Qt 主线程；emit 是轻量操作，不会触发钩子超时
                    self.esc_pressed.emit()
            except Exception as e:
                log.warning("keyboard hook handler error: %s", e)
        # 必须调用 CallNextHookEx 让事件继续传播，否则会"吃掉"键盘事件
        user32 = ctypes.windll.user32
        return user32.CallNextHookEx(self._hook, nCode, wParam, lParam)
