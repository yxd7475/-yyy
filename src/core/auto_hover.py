"""无感自动翻译：轮询鼠标位置，静止超过阈值就触发翻译。"""
from __future__ import annotations

import logging
import time
from typing import Optional

from PySide6.QtCore import QObject, Signal, QTimer, QPoint
from PySide6.QtGui import QCursor

log = logging.getLogger(__name__)


class AutoHoverMonitor(QObject):
    """轮询鼠标位置，静止超过 idle_ms → emit translate_triggered(QPoint)。

    鼠标移动超过阈值 → emit mouse_moved()（用于关闭 overlay 并重新计时）。
    """

    translate_triggered = Signal(QPoint)  # 鼠标逻辑坐标
    mouse_moved = Signal()

    def __init__(self, config) -> None:
        super().__init__()
        self.config = config
        self._timer = QTimer(self)
        self._timer.setInterval(100)  # 100ms 轮询
        self._timer.timeout.connect(self._check)
        self._last_pos: Optional[QPoint] = None
        self._stable_since: Optional[float] = None
        self._armed = True  # 是否允许下一次触发
        self._suppress_until = 0.0  # 抑制期：刚触发后短期内不再触发
        self._fail_count = 0  # 连续失败次数
        self._fail_suppress_until = 0.0  # 失败后的退避期

    def start(self) -> None:
        self._last_pos = None
        self._stable_since = None
        self._armed = True
        self._timer.start()
        log.info("AutoHoverMonitor started (idle=%dms threshold=%dpx)",
                 self.config.auto_hover_idle_ms,
                 self.config.auto_hover_move_threshold)

    def stop(self) -> None:
        self._timer.stop()
        log.info("AutoHoverMonitor stopped")

    def arm(self) -> None:
        """允许下一次触发。翻译完成后或鼠标移动后调用。"""
        self._armed = True

    def suppress(self, seconds: float) -> None:
        """抑制接下来 N 秒内的触发。用于刚关闭 overlay 后避免立即重新触发。"""
        self._suppress_until = max(self._suppress_until, time.monotonic() + seconds)

    def reset_idle(self) -> None:
        """重置 idle 计时器，让 _stable_since 从下次 _check 开始重新计时。

        用于关闭 overlay 后：要求鼠标再静止 idle_ms 才能重新触发，
        而不是沿用关闭前的静止时长立即触发。
        """
        self._last_pos = None
        self._stable_since = None

    def disarm(self) -> None:
        """禁止触发。如选区时、设置面板打开时。"""
        self._armed = False

    def notify_failure(self) -> None:
        """OCR/翻译失败时调用：连续失败则退避。"""
        self._fail_count += 1
        # 失败次数越多，退避越久：10s → 30s → 60s
        backoff = min(10 * (2 ** max(0, self._fail_count - 1)), 60)
        self._fail_suppress_until = time.monotonic() + backoff
        log.warning("[auto-hover] failed %d times, backing off %ds",
                    self._fail_count, backoff)

    def notify_success(self) -> None:
        """成功后清零失败计数。"""
        self._fail_count = 0
        self._fail_suppress_until = 0.0

    def _check(self) -> None:
        pos = QCursor.pos()
        now = time.monotonic()

        # 鼠标移动检测：无论是否在抑制期都更新位置
        if self._last_pos is None:
            self._last_pos = pos
            self._stable_since = now
            return

        dx = pos.x() - self._last_pos.x()
        dy = pos.y() - self._last_pos.y()
        if abs(dx) + abs(dy) > self.config.auto_hover_move_threshold:
            self._last_pos = pos
            self._stable_since = now
            if not self._armed:
                self._armed = True
            self.mouse_moved.emit()
            return

        # 检查各种抑制条件
        if now < self._suppress_until:
            return
        if now < self._fail_suppress_until:
            return
        if not self._armed or self._stable_since is None:
            return

        # 鼠标静止
        elapsed_ms = (now - self._stable_since) * 1000
        if elapsed_ms >= self.config.auto_hover_idle_ms:
            log.info("[auto-hover] mouse stable %.0fms @ %s",
                     elapsed_ms, (pos.x(), pos.y()))
            self._armed = False
            # 触发后短期内（2s）不再触发，避免鼠标位置静止时反复刷新
            self._suppress_until = now + 2.0
            self.translate_triggered.emit(pos)
