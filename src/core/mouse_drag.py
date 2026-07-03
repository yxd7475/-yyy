"""全局鼠标拖动监听器：左键按下→松开形成矩形，无视觉反馈。

用 Windows 低级鼠标钩子 (WH_MOUSE_LL) 捕获全局左键事件。
钩子回调在 Windows 钩子线程，通过 Qt 信号切到主线程处理。
"""
from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from typing import Optional, Tuple

from PySide6.QtCore import QObject, Signal, QPoint

log = logging.getLogger(__name__)


WH_MOUSE_LL = 14
HC_ACTION = 0
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


# LRESULT CALLBACK LowLevelMouseProc(int nCode, WPARAM wParam, LPARAM lParam)
# 64 位 Windows: WPARAM / LPARAM 都是 8 字节，用 c_size_t 接收
HOOKPROC = ctypes.WINFUNCTYPE(
    ctypes.c_long,    # LRESULT
    ctypes.c_int,     # nCode
    ctypes.c_size_t,  # WPARAM
    ctypes.c_size_t,  # LPARAM
)


class MouseDragMonitor(QObject):
    """全局鼠标拖动监听器。

    左键按下 → 记录起点
    左键松开 → emit drag_rect(QPoint start, QPoint end)
    坐标都是物理像素（屏幕坐标）。
    """

    drag_rect = Signal(QPoint, QPoint)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._hook = None
        self._hook_proc = None  # 必须保活，否则 GC 后钩子崩溃
        self._start: Optional[Tuple[int, int]] = None
        self._enabled = True  # 临时禁用（如框选模式期间）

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

        self._hook_proc = HOOKPROC(self._low_level_mouse_handler)
        self._hook = user32.SetWindowsHookExW(
            WH_MOUSE_LL, self._hook_proc, None, 0
        )
        if self._hook:
            log.info("MouseDragMonitor started")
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
        self._start = None
        log.info("MouseDragMonitor stopped")

    def set_enabled(self, enabled: bool) -> None:
        """临时禁用/启用：不影响钩子，只忽略事件。"""
        self._enabled = enabled
        if not enabled:
            self._start = None

    def _low_level_mouse_handler(self, nCode, wParam, lParam):
        if nCode == HC_ACTION and self._enabled and lParam:
            try:
                hook_struct = MSLLHOOKSTRUCT.from_address(lParam)
                x, y = hook_struct.pt.x, hook_struct.pt.y
                if wParam == WM_LBUTTONDOWN:
                    self._start = (x, y)
                elif wParam == WM_LBUTTONUP and self._start is not None:
                    end = (x, y)
                    start = self._start
                    self._start = None
                    # 跨线程发到 Qt 主线程；emit 是轻量操作，不会触发钩子超时
                    self.drag_rect.emit(QPoint(*start), QPoint(*end))
            except Exception as e:
                log.warning("mouse hook handler error: %s", e)
        # 必须调用 CallNextHookEx 让事件继续传播，否则会"吃掉"鼠标事件
        user32 = ctypes.windll.user32
        return user32.CallNextHookEx(self._hook, nCode, wParam, lParam)
