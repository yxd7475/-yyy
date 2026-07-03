"""QApplication 入口。"""
from __future__ import annotations

import logging
import os
import sys
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from src.config import Config
from src.tray import TrayController
from src.controller import TranslationController

log = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )

    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Glass Translator")

    config = Config.load()
    log.info("config: ocr=%s translator=%s %s→%s",
             config.ocr_engine, config.translator_engine,
             config.src_lang, config.dest_lang)

    controller = TranslationController(config)
    tray = TrayController(config)

    tray.request_select.connect(controller.select_region)
    tray.request_close_overlay.connect(controller.close_overlay)
    tray.hover_pressed.connect(controller.on_hover_pressed)
    tray.hover_released.connect(controller.on_hover_released)
    tray.toggle_auto_hover.connect(controller.set_auto_hover_enabled)

    def _on_auto_hover_toggled(enabled: bool):
        config.auto_hover_enabled = enabled
        try:
            config.save()
        except Exception:
            log.exception("config save failed")
        log.info("auto-hover %s", "enabled" if enabled else "disabled")

    tray.toggle_auto_hover.connect(_on_auto_hover_toggled)

    def _on_toggle_mode():
        new_mode = controller.toggle_trigger_mode()
        tray.sync_mode_action(new_mode)

    tray.toggle_mode.connect(_on_toggle_mode)

    def _on_settings():
        from src.ui.settings_dialog import SettingsDialog
        dlg = SettingsDialog(config, parent=None)
        if dlg.exec() == dlg.Accepted:
            controller.reload_config()
            tray.reload_hotkeys()
            tray.sync_mode_action(config.trigger_mode)

    def _on_quit():
        log.info("quit requested")
        try:
            controller.quit()
        except Exception as e:
            log.warning("controller.quit failed: %s", e)
        tray.stop()
        # 给 keyboard 库的低级 hook 线程一点时间清理
        time.sleep(0.15)
        app.quit()
        # 跳过 keyboard 库 atexit 钩子可能导致的 exit code 127
        os._exit(0)

    tray.request_settings.connect(_on_settings)
    tray.request_quit.connect(_on_quit)

    tray.start(app)

    log.info("Glass Translator 启动。托盘已显示。")
    log.info("快捷键: Ctrl+Alt+T 框选 / Esc 关闭 / Ctrl+Shift 悬停翻译")

    # 启动 500ms 后弹气泡提示用法
    def _show_intro():
        auto_state = "开" if config.auto_hover_enabled else "关"
        tray.show_message(
            "Glass Translator 已启动",
            f"左键托盘 或 Ctrl+Alt+T → 框选翻译区域\n"
            f"Esc → 关闭译文\n"
            f"Ctrl+Shift → 悬停翻译（手动）\n"
            f"无感自动翻译: {auto_state}（可在托盘菜单切换）",
        )
    QTimer.singleShot(500, _show_intro)

    exit_code = app.exec()
    sys.exit(exit_code)
