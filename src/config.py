"""配置 dataclass，持久化到 %APPDATA%/GlassTranslator/config.json"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict, field
from pathlib import Path


APP_NAME = "GlassTranslator"


def config_dir() -> Path:
    return Path.home() / "AppData" / "Roaming" / APP_NAME


def config_path() -> Path:
    return config_dir() / "config.json"


@dataclass
class Config:
    ocr_engine: str = "rapid"
    translator_engine: str = "mymemory"
    src_lang: str = "en"
    dest_lang: str = "zh-CN"
    hotkey_hover: str = "ctrl+shift"
    hotkey_select: str = "ctrl+alt+t"
    hotkey_close: str = "esc"
    hover_region_size: tuple[int, int] = (400, 300)
    overlay_bg: str = "#1a1a1a"
    overlay_fg: str = "#ffffff"
    overlay_alpha: int = 255
    overlay_pad: int = 6
    overlay_font_size: int = 14  # 译文气泡字体大小（逻辑像素）
    theme: str = "dark"
    hover_hide_delay_ms: int = 800
    proxy: str = ""
    # 无感自动翻译：默认关闭（改为拖动选区方式）
    auto_hover_enabled: bool = False
    auto_hover_idle_ms: int = 800
    auto_hover_move_threshold: int = 8
    # 拖动选区翻译：左键拖动形成矩形，松开后翻译矩形内文本
    # 最小尺寸阈值（物理像素）：小于此值视为单击，忽略
    drag_min_size: tuple[int, int] = (30, 15)
    # 译文显示后停留多久自动消失（毫秒，0=不自动消失，需手动按 Esc 关闭）
    overlay_display_ms: int = 0
    # 翻译前显示区域边框的预览时间（毫秒，0=不显示）
    pre_hover_border_ms: int = 600
    # 触发模式：auto=鼠标静止自动触发 / manual=按住 Ctrl 触发
    trigger_mode: str = "auto"
    # 译文气泡相对原文的位置：right / left / below
    bubble_position: str = "right"
    # 气泡是否同时显示原文（对照模式）
    bubble_show_original: bool = True
    # 智能选择：截取鼠标周围多大区域做 OCR（物理像素）。
    # 小区域 OCR 更快，但可能切到文本边缘。400x250 大约能容纳一行长文本。
    selection_region_size: tuple[int, int] = (400, 250)
    # 段落合并阈值：相邻两行垂直间距小于此值则合并为一段（物理像素）
    paragraph_merge_gap: int = 20

    @classmethod
    def load(cls) -> "Config":
        p = config_path()
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                data["hover_region_size"] = tuple(data.get("hover_region_size", (400, 300)))
                data["drag_min_size"] = tuple(data.get("drag_min_size", (30, 15)))
                return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
            except Exception:
                pass
        return cls()

    def save(self) -> None:
        config_dir().mkdir(parents=True, exist_ok=True)
        config_path().write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
