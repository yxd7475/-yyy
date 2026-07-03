"""设置对话框：OCR / 翻译 / 语言 / 热键 / 覆盖层 / 代理。"""
from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QFont, QColor
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QHBoxLayout, QGridLayout,
    QComboBox, QLineEdit, QPushButton, QLabel, QSpinBox, QCheckBox,
    QTabWidget, QWidget, QColorDialog, QGroupBox, QSizePolicy,
)

from src.config import Config

log = logging.getLogger(__name__)


OCR_ENGINES = [
    ("rapid", "RapidOCR (中英文，本地)"),
    ("windows", "Windows OCR (系统自带)"),
]

TRANSLATOR_ENGINES = [
    ("mymemory", "MyMemory (免费，可直连)"),
    ("google", "Google 翻译 (免费，需代理)"),
    ("libre", "LibreTranslate (公共实例)"),
]

LANGS = [
    ("auto", "自动检测"),
    ("en", "英文"),
    ("zh-CN", "中文(简)"),
    ("zh-TW", "中文(繁)"),
    ("ja", "日文"),
    ("ko", "韩文"),
    ("fr", "法文"),
    ("de", "德文"),
    ("es", "西班牙文"),
    ("ru", "俄文"),
]


class KeyCaptureEdit(QLineEdit):
    """按一次组合键就把按下内容填进去；点击聚焦后清空等待。"""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setReadOnly(True)
        self.setPlaceholderText("点击后按键录入")
        self.setFocusPolicy(Qt.StrongFocus)

    def mousePressEvent(self, e):
        self.clear()
        self.setFocus()
        self.setPlaceholderText("按键录入中...")

    def keyPressEvent(self, e):
        key = e.key()
        if key in (Qt.Key_Backspace, Qt.Key_Delete, Qt.Key_Escape):
            self.setText("")
            self.clearFocus()
            return
        mods = []
        if e.modifiers() & Qt.ControlModifier:
            mods.append("ctrl")
        if e.modifiers() & Qt.AltModifier:
            mods.append("alt")
        if e.modifiers() & Qt.ShiftModifier:
            mods.append("shift")
        if e.modifiers() & Qt.MetaModifier:
            mods.append("win")
        if not mods and key in (Qt.Key_Control, Qt.Key_Alt, Qt.Key_Shift, Qt.Key_Meta):
            return
        key_name = Qt.Key(key).name.lower()
        if key_name.startswith("key_"):
            key_name = key_name[4:]
        combo = "+".join(mods + [key_name])
        self.setText(combo)
        self.clearFocus()


class SettingsDialog(QDialog):
    """设置对话框：保存后写回 Config 并 emit saved。"""

    def __init__(self, config: Config, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Glass Translator 设置")
        self.setMinimumWidth(520)
        self.config = config
        self._build_ui()
        self._load_from_config()

    def _build_ui(self) -> None:
        tabs = QTabWidget()
        tabs.addTab(self._build_general_tab(), "通用")
        tabs.addTab(self._build_hotkey_tab(), "热键")
        tabs.addTab(self._build_overlay_tab(), "覆盖层")
        tabs.addTab(self._build_proxy_tab(), "代理")

        root = QVBoxLayout(self)
        root.addWidget(tabs)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        b_apply = QPushButton("应用并保存")
        b_apply.clicked.connect(self._on_apply)
        b_cancel = QPushButton("取消")
        b_cancel.clicked.connect(self.reject)
        btn_row.addWidget(b_apply)
        btn_row.addWidget(b_cancel)
        root.addLayout(btn_row)

    def _build_general_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)

        self.cmb_ocr = QComboBox()
        for k, label in OCR_ENGINES:
            self.cmb_ocr.addItem(label, k)
        form.addRow("OCR 引擎：", self.cmb_ocr)

        self.cmb_translator = QComboBox()
        for k, label in TRANSLATOR_ENGINES:
            self.cmb_translator.addItem(label, k)
        form.addRow("翻译引擎：", self.cmb_translator)

        self.cmb_src = QComboBox()
        self.cmb_dst = QComboBox()
        for k, label in LANGS:
            self.cmb_src.addItem(label, k)
            self.cmb_dst.addItem(label, k)
        form.addRow("源语言：", self.cmb_src)
        form.addRow("目标语言：", self.cmb_dst)

        self.chk_auto_hover = QCheckBox("开启无感翻译（鼠标停留自动翻译，无需按键）")
        self.chk_auto_hover.setChecked(self.config.auto_hover_enabled)
        form.addRow("", self.chk_auto_hover)

        self.cmb_mode = QComboBox()
        self.cmb_mode.addItem("自动（鼠标静止自动翻译）", "auto")
        self.cmb_mode.addItem("手动（按住 Ctrl+Shift 翻译，松开消失）", "manual")
        form.addRow("触发模式：", self.cmb_mode)

        self.cmb_bubble_pos = QComboBox()
        self.cmb_bubble_pos.addItem("右侧", "right")
        self.cmb_bubble_pos.addItem("左侧", "left")
        self.cmb_bubble_pos.addItem("下方", "below")
        form.addRow("气泡位置：", self.cmb_bubble_pos)

        self.chk_show_original = QCheckBox("气泡内同时显示原文（对照模式）")
        self.chk_show_original.setChecked(self.config.bubble_show_original)
        form.addRow("", self.chk_show_original)

        self.spin_sel_w = QSpinBox()
        self.spin_sel_w.setRange(200, 1920)
        self.spin_sel_h = QSpinBox()
        self.spin_sel_h.setRange(150, 1440)
        form.addRow("OCR 扫描区域 宽：", self.spin_sel_w)
        form.addRow("OCR 扫描区域 高：", self.spin_sel_h)

        self.spin_para_gap = QSpinBox()
        self.spin_para_gap.setRange(0, 100)
        self.spin_para_gap.setSuffix(" px")
        form.addRow("段落合并间距：", self.spin_para_gap)

        self.spin_idle = QSpinBox()
        self.spin_idle.setRange(100, 3000)
        self.spin_idle.setSingleStep(100)
        self.spin_idle.setSuffix(" ms")
        form.addRow("鼠标静止触发延迟：", self.spin_idle)

        self.spin_move = QSpinBox()
        self.spin_move.setRange(1, 50)
        self.spin_move.setSuffix(" px")
        form.addRow("鼠标移动判定阈值：", self.spin_move)

        return w

    def _build_hotkey_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.edit_select = KeyCaptureEdit(self.config.hotkey_select)
        self.edit_close = KeyCaptureEdit(self.config.hotkey_close)
        self.edit_hover = KeyCaptureEdit(self.config.hotkey_hover)
        form.addRow("框选翻译：", self.edit_select)
        form.addRow("关闭覆盖：", self.edit_close)
        form.addRow("悬停模式：", self.edit_hover)
        tip = QLabel("提示：单击输入框，然后按下组合键即可录入。\n"
                    "清空后按 Esc 取消录入。悬停模式建议使用 ctrl+shift。")
        tip.setStyleSheet("color:#888;")
        form.addRow("", tip)
        return w

    def _build_overlay_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)

        self.lbl_bg = QLabel(self.config.overlay_bg)
        self.lbl_bg.setMinimumHeight(28)
        self.lbl_bg.setAutoFillBackground(True)
        self._refresh_color_swatch(self.lbl_bg, self.config.overlay_bg)
        b_bg = QPushButton("选择...")
        b_bg.clicked.connect(lambda: self._pick_color(self.lbl_bg))
        form.addRow("背景色：", self._hbox(self.lbl_bg, b_bg))

        self.lbl_fg = QLabel(self.config.overlay_fg)
        self.lbl_fg.setMinimumHeight(28)
        self.lbl_fg.setAutoFillBackground(True)
        self._refresh_color_swatch(self.lbl_fg, self.config.overlay_fg)
        b_fg = QPushButton("选择...")
        b_fg.clicked.connect(lambda: self._pick_color(self.lbl_fg))
        form.addRow("文字色：", self._hbox(self.lbl_fg, b_fg))

        self.spin_alpha = QSpinBox()
        self.spin_alpha.setRange(0, 255)
        form.addRow("不透明度 (0-255)：", self.spin_alpha)

        self.spin_pad = QSpinBox()
        self.spin_pad.setRange(0, 32)
        form.addRow("内边距 (px)：", self.spin_pad)

        self.spin_hover_w = QSpinBox()
        self.spin_hover_w.setRange(160, 1920)
        self.spin_hover_h = QSpinBox()
        self.spin_hover_h.setRange(120, 1440)
        form.addRow("悬停模式区域 宽：", self.spin_hover_w)
        form.addRow("悬停模式区域 高：", self.spin_hover_h)

        self.spin_hide_delay = QSpinBox()
        self.spin_hide_delay.setRange(0, 5000)
        self.spin_hide_delay.setSingleStep(100)
        self.spin_hide_delay.setSuffix(" ms")
        form.addRow("悬停模式松开后关闭延迟：", self.spin_hide_delay)

        self.spin_overlay_display = QSpinBox()
        self.spin_overlay_display.setRange(0, 60000)
        self.spin_overlay_display.setSingleStep(1000)
        self.spin_overlay_display.setSuffix(" ms (0=不消失)")
        form.addRow("译文显示时长：", self.spin_overlay_display)

        self.spin_preview_border = QSpinBox()
        self.spin_preview_border.setRange(0, 2000)
        self.spin_preview_border.setSingleStep(100)
        self.spin_preview_border.setSuffix(" ms (0=不显示)")
        form.addRow("翻译前区域预览时长：", self.spin_preview_border)

        return w

    def _build_proxy_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.edit_proxy = QLineEdit(self.config.proxy)
        self.edit_proxy.setPlaceholderText("例如 http://127.0.0.1:7890 （留空=直连）")
        form.addRow("HTTP/HTTPS 代理：", self.edit_proxy)
        tip = QLabel("Google 翻译在中国大陆必须设置代理。\n"
                    "MyMemory 通常可直连。LibreTranslate 视实例而定。")
        tip.setStyleSheet("color:#888;")
        form.addRow("", tip)
        return w

    @staticmethod
    def _hbox(*widgets) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        for x in widgets:
            lay.addWidget(x)
        lay.addStretch(1)
        return w

    @staticmethod
    def _refresh_color_swatch(lbl: QLabel, hex_color: str) -> None:
        c = QColor(hex_color)
        pal = lbl.palette()
        pal.setColor(lbl.backgroundRole(), c)
        pal.setColor(lbl.foregroundRole(),
                     QColor("#ffffff") if c.lightness() < 128 else QColor("#000000"))
        lbl.setPalette(pal)
        lbl.setText(hex_color)

    def _pick_color(self, lbl: QLabel) -> None:
        cur = QColor(lbl.text())
        c = QColorDialog.getColor(cur, self, "选择颜色")
        if c.isValid():
            hex_ = c.name()
            self._refresh_color_swatch(lbl, hex_)

    def _load_from_config(self) -> None:
        c = self.config
        self._set_combo(self.cmb_ocr, c.ocr_engine)
        self._set_combo(self.cmb_translator, c.translator_engine)
        self._set_combo(self.cmb_src, c.src_lang)
        self._set_combo(self.cmb_dst, c.dest_lang)
        self.spin_alpha.setValue(c.overlay_alpha)
        self.spin_pad.setValue(c.overlay_pad)
        self.spin_hover_w.setValue(c.hover_region_size[0])
        self.spin_hover_h.setValue(c.hover_region_size[1])
        self.spin_hide_delay.setValue(c.hover_hide_delay_ms)
        self.spin_overlay_display.setValue(c.overlay_display_ms)
        self.spin_preview_border.setValue(c.pre_hover_border_ms)
        self.spin_idle.setValue(c.auto_hover_idle_ms)
        self.spin_move.setValue(c.auto_hover_move_threshold)
        self._set_combo(self.cmb_mode, c.trigger_mode)
        self._set_combo(self.cmb_bubble_pos, c.bubble_position)
        self.chk_show_original.setChecked(c.bubble_show_original)
        self.spin_sel_w.setValue(c.selection_region_size[0])
        self.spin_sel_h.setValue(c.selection_region_size[1])
        self.spin_para_gap.setValue(c.paragraph_merge_gap)

    @staticmethod
    def _set_combo(cmb: QComboBox, value: str) -> None:
        idx = cmb.findData(value)
        if idx >= 0:
            cmb.setCurrentIndex(idx)

    def _on_apply(self) -> None:
        c = self.config
        c.ocr_engine = self.cmb_ocr.currentData()
        c.translator_engine = self.cmb_translator.currentData()
        c.src_lang = self.cmb_src.currentData()
        c.dest_lang = self.cmb_dst.currentData()
        c.hotkey_select = self.edit_select.text().strip() or c.hotkey_select
        c.hotkey_close = self.edit_close.text().strip() or c.hotkey_close
        c.hotkey_hover = self.edit_hover.text().strip() or c.hotkey_hover
        c.overlay_bg = self.lbl_bg.text()
        c.overlay_fg = self.lbl_fg.text()
        c.overlay_alpha = self.spin_alpha.value()
        c.overlay_pad = self.spin_pad.value()
        c.hover_region_size = (self.spin_hover_w.value(), self.spin_hover_h.value())
        c.hover_hide_delay_ms = self.spin_hide_delay.value()
        c.overlay_display_ms = self.spin_overlay_display.value()
        c.pre_hover_border_ms = self.spin_preview_border.value()
        c.proxy = self.edit_proxy.text().strip()
        prev_auto_enabled = c.auto_hover_enabled
        c.auto_hover_enabled = self.chk_auto_hover.isChecked()
        c.auto_hover_idle_ms = self.spin_idle.value()
        c.auto_hover_move_threshold = self.spin_move.value()
        c.trigger_mode = self.cmb_mode.currentData()
        c.bubble_position = self.cmb_bubble_pos.currentData()
        c.bubble_show_original = self.chk_show_original.isChecked()
        c.selection_region_size = (self.spin_sel_w.value(), self.spin_sel_h.value())
        c.paragraph_merge_gap = self.spin_para_gap.value()
        try:
            c.save()
            log.info("config saved → %s", c.config_path())
        except Exception as e:
            log.exception("config save failed: %s", e)
        self.accept()
