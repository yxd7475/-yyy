"""屏幕截取：mss 全屏 / 区域截屏，返回 PIL.Image。"""
from __future__ import annotations

import mss
from PIL import Image


def grab_full_screen(monitor_index: int = 1) -> Image.Image:
    """截取整个主屏。monitor_index=1 是主屏。"""
    with mss.mss() as sct:
        mon = sct.monitors[monitor_index]
        shot = sct.grab(mon)
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def grab_region(x: int, y: int, w: int, h: int) -> Image.Image:
    """截取指定区域（屏幕坐标，物理像素）。"""
    monitor = {"top": y, "left": x, "width": w, "height": h}
    with mss.mss() as sct:
        shot = sct.grab(monitor)
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def grab_primary_screen_size() -> tuple[int, int]:
    """返回主屏物理像素尺寸 (w, h)。"""
    with mss.mss() as sct:
        mon = sct.monitors[1]
        return mon["width"], mon["height"]


def grab_primary_screen_origin() -> tuple[int, int]:
    """主屏原点（多显示器时可能不是 0,0）。"""
    with mss.mss() as sct:
        mon = sct.monitors[1]
        return mon["left"], mon["top"]
