"""流程控制器：协调 region_selector / capture / OCR / translator / overlay。"""
from __future__ import annotations

import logging
import threading
from typing import List, Optional

from PySide6.QtCore import QObject, Signal, QRect, QTimer
from PySide6.QtGui import QGuiApplication

from src.config import Config
from src.core.capture import grab_region
from src.core.ocr_base import OcrBox
from src.core.ocr_factory import create_engine

log = logging.getLogger(__name__)


class TranslationController(QObject):
    """协调各模块的流程控制器。"""

    ocr_finished = Signal(list)  # List[OcrBox]
    translate_finished = Signal(list, list)  # List[OcrBox], List[str]
    # 工作线程通知主线程关闭预览边框（QWidget 不能跨线程操作）
    hide_preview_requested = Signal()

    def __init__(self, config: Config) -> None:
        super().__init__()
        self.config = config
        self._region_selector: Optional[object] = None
        self._overlay = None
        self._engine = None
        self._hover_active = False
        self._hover_hide_timer: Optional[QTimer] = None
        self._overlay_display_timer: Optional[QTimer] = None
        self._preview_border = None
        self._auto_hover = None
        self._mouse_drag = None
        self._quitting = False  # 退出标志，worker 线程检查后不再 emit 信号
        self._overlay_dismissed = False  # 用户主动关闭 overlay 后，正在进行的翻译结果不再显示
        self._keyboard_monitor = None  # 全局键盘监听（Esc 关闭 overlay）

        # 应用代理设置
        self._apply_proxy()

        # 翻译完成 → 显示覆盖
        self.translate_finished.connect(self._show_overlay)
        # 工作线程请求关闭预览边框
        self.hide_preview_requested.connect(self._hide_preview_border)

        # 启动全局键盘监听（Esc 关闭 overlay，替代 keyboard 库的 Esc 钩子）
        self._init_keyboard_monitor()

        # 启动无感自动翻译监听（受 auto_hover_enabled 控制）
        self._init_auto_hover()

        # 启动全局鼠标拖动监听（主要触发方式）
        self._init_mouse_drag()

        # 后台预加载 OCR 引擎（避免首次翻译等 3 秒）
        QTimer.singleShot(200, self._preload_engine)

    def _preload_engine(self) -> None:
        """后台线程预加载 OCR 引擎。"""
        def _load():
            try:
                self.get_engine()
                log.info("OCR engine preloaded")
            except Exception as e:
                log.warning("preload OCR failed: %s", e)
        threading.Thread(target=_load, daemon=True).start()

    def quit(self) -> None:
        """退出前清理：标记退出，停止所有计时器和监听。"""
        self._quitting = True
        if self._hover_hide_timer is not None:
            self._hover_hide_timer.stop()
        if self._overlay_display_timer is not None:
            self._overlay_display_timer.stop()
        if self._auto_hover is not None:
            try:
                self._auto_hover.stop()
            except Exception:
                pass
        if self._mouse_drag is not None:
            try:
                self._mouse_drag.stop()
            except Exception:
                pass
        if self._keyboard_monitor is not None:
            try:
                self._keyboard_monitor.stop()
            except Exception:
                pass
        self._hide_preview_border()
        if self._overlay is not None:
            try:
                self._overlay.close()
            except Exception:
                pass
            self._overlay = None

    def _init_auto_hover(self) -> None:
        from src.core.auto_hover import AutoHoverMonitor
        self._auto_hover = AutoHoverMonitor(self.config)
        self._auto_hover.translate_triggered.connect(self.on_auto_hover)
        # 不再用 mouse_moved 关 overlay；只用来重置 idle 计时器
        if self.config.auto_hover_enabled:
            self._auto_hover.start()

    def _init_mouse_drag(self) -> None:
        from src.core.mouse_drag import MouseDragMonitor
        self._mouse_drag = MouseDragMonitor()
        self._mouse_drag.drag_rect.connect(self.on_drag_rect)
        self._mouse_drag.start()

    def _init_keyboard_monitor(self) -> None:
        """初始化全局键盘监听（Esc 关闭 overlay）。

        keyboard 库的 WH_KEYBOARD_LL 钩子会被 Windows 静默卸载，
        导致按 Esc 没反应。本模块自己实现钩子，与 MouseDragMonitor 同模式，
        在 Qt 主线程安装，依赖 Qt 事件循环泵消息，长时间稳定。
        """
        from src.core.keyboard_hook import KeyboardMonitor
        self._keyboard_monitor = KeyboardMonitor()
        self._keyboard_monitor.esc_pressed.connect(self.close_overlay)
        self._keyboard_monitor.start()

    def set_auto_hover_enabled(self, enabled: bool) -> None:
        if self._auto_hover is None:
            return
        if enabled:
            self._auto_hover.start()
        else:
            self._auto_hover.stop()
            self.close_overlay()

    def toggle_trigger_mode(self) -> None:
        """切换 auto/manual 模式。"""
        if self.config.trigger_mode == "auto":
            self.config.trigger_mode = "manual"
            if self._auto_hover is not None:
                self._auto_hover.stop()
        else:
            self.config.trigger_mode = "auto"
            if self._auto_hover is not None:
                self._auto_hover.start()
        try:
            self.config.save()
        except Exception:
            pass
        log.info("trigger_mode toggled → %s", self.config.trigger_mode)
        return self.config.trigger_mode

    def _apply_proxy(self) -> None:
        from src.core.translator import set_proxy
        set_proxy(self.config.proxy)
        log.info("proxy applied: %s", self.config.proxy or "(direct)")

    def reload_config(self) -> None:
        """设置面板保存后调用：重置 OCR 引擎 + 代理。热键由 TrayController 重载。"""
        self._engine = None
        self._apply_proxy()
        # 重启 auto_hover（idle_ms 等参数可能变了）
        if self._auto_hover is not None:
            was_running = self._auto_hover._timer.isActive()
            self._auto_hover.stop()
            if was_running and self.config.auto_hover_enabled:
                self._auto_hover.start()
        log.info("config reloaded: ocr=%s translator=%s %s→%s",
                 self.config.ocr_engine, self.config.translator_engine,
                 self.config.src_lang, self.config.dest_lang)

    def get_engine(self):
        if self._engine is None:
            self._engine = create_engine(self.config.ocr_engine, self.config.src_lang)
            log.info("OCR engine: %s", self._engine.name)
        return self._engine

    def select_region(self) -> None:
        """启动框选模式。"""
        from src.core.region_selector import RegionSelector
        if self._region_selector is not None:
            return
        # 关闭已有 overlay，避免视觉干扰
        self.close_overlay()
        # 选区期间暂停无感翻译
        if self._auto_hover is not None:
            self._auto_hover.disarm()
        # 选区期间暂停拖动监听，避免冲突
        if self._mouse_drag is not None:
            self._mouse_drag.set_enabled(False)
        sel = RegionSelector()
        sel.region_selected.connect(self._on_region_selected)
        sel.cancelled.connect(lambda: log.info("region selection cancelled"))
        sel.destroyed.connect(self._on_selector_destroyed)
        self._region_selector = sel
        sel.start()

    def close_overlay(self) -> None:
        # 标记用户已主动关闭：正在进行的翻译完成后不再显示
        self._overlay_dismissed = True
        # 取消所有计时器
        if self._hover_hide_timer is not None:
            self._hover_hide_timer.stop()
        if self._overlay_display_timer is not None:
            self._overlay_display_timer.stop()
        self._hide_preview_border()
        # 禁用 Esc 监听（overlay 关闭后不再拦截 Esc）
        if self._keyboard_monitor is not None:
            self._keyboard_monitor.set_enabled(False)
        if self._overlay is not None:
            try:
                self._overlay.close()
            except Exception:
                pass
            self._overlay = None
            log.info("overlay closed")
        # overlay 关闭后：重置 idle 计时器，要求鼠标再静止 idle_ms 才能重新触发
        # （不能用 suppress，因为 suppress 过期后旧 _stable_since 仍会让 elapsed_ms > idle_ms）
        if self._auto_hover is not None and self.config.auto_hover_enabled:
            self._auto_hover.reset_idle()
            self._auto_hover.arm()

    def _enable_esc_monitor(self) -> None:
        """overlay 显示后启用 Esc 监听。"""
        if self._keyboard_monitor is not None:
            self._keyboard_monitor.set_enabled(True)

    # ------------------------------------------------------------------
    # 悬停翻译模式
    # ------------------------------------------------------------------
    def on_hover_pressed(self) -> None:
        """Ctrl+Shift 按下 → 触发翻译。
        - manual 模式：按下即翻译
        - auto 模式：忽略（auto 模式靠 AutoHoverMonitor 自动触发）
        """
        if self.config.trigger_mode != "manual":
            return
        if self._hover_active:
            return
        self._hover_active = True
        if self._hover_hide_timer is not None:
            self._hover_hide_timer.stop()
        if self._overlay_display_timer is not None:
            self._overlay_display_timer.stop()

        cursor = QGuiApplication.primaryScreen().cursor()
        pos = cursor.pos()
        self._capture_and_process_at_cursor(pos, tag="manual")

    def on_auto_hover(self, pos) -> None:
        """无感模式：鼠标静止 → 截取鼠标周围区域 → OCR → 翻译。"""
        if self._hover_active:
            return
        self._hover_active = True
        # 抑制 6 秒覆盖翻译流程，避免翻译期间又触发
        if self._auto_hover is not None:
            self._auto_hover.suppress(6.0)
        # 无感模式下取消任何关闭计时器
        if self._hover_hide_timer is not None:
            self._hover_hide_timer.stop()
        self._capture_and_process_at_cursor(pos, tag="auto-hover")

    def on_drag_rect(self, start, end) -> None:
        """全局拖动选区：起点终点形成矩形 → OCR 整个矩形 → 合并文本翻译 → 显示气泡。

        无视觉反馈，不显示选区边框。阈值过滤单击和小拖动。
        """
        if self._hover_active:
            return
        # 重置 dismissed 标志，允许显示新结果
        self._overlay_dismissed = False
        # 计算矩形（start/end 都是物理坐标）
        x = min(start.x(), end.x())
        y = min(start.y(), end.y())
        w = abs(end.x() - start.x())
        h = abs(end.y() - start.y())
        # 阈值过滤：太小则当作正常单击，不触发翻译
        min_w, min_h = self.config.drag_min_size
        if w < min_w or h < min_h:
            log.info("[drag] too small %dx%d (min %dx%d), ignored",
                     w, h, min_w, min_h)
            return
        log.info("[drag] rect (%d,%d) %dx%d", x, y, w, h)
        self._hover_active = True
        # 关闭已有 overlay
        if self._overlay is not None:
            try:
                self._overlay.close()
            except Exception:
                pass
            self._overlay = None
        # 暂停拖动监听，避免翻译期间重复触发
        if self._mouse_drag is not None:
            self._mouse_drag.set_enabled(False)
        # 暂停 auto_hover（如果启用）
        if self._auto_hover is not None:
            self._auto_hover.disarm()

        def work():
            try:
                if self._quitting:
                    return
                img = grab_region(x, y, w, h)
                if self._quitting:
                    return
                log.info("[drag] captured: %s", img.size)
                engine = self.get_engine()
                boxes = engine.recognize(img, (x, y))
                if self._quitting:
                    return
                log.info("[drag] OCR: %d boxes", len(boxes))
                if not boxes:
                    log.info("[drag] no text found")
                    self._safe_emit(self.ocr_finished, [])
                    self._safe_emit(self.translate_finished, [], [])
                    return
                # 合并所有 box 文本为一个段落
                from src.core.ocr_base import OcrBox as _OcrBox
                has_ascii = any(ord(c) < 128 for b in boxes for c in b.text)
                joiner = " " if has_ascii else ""
                merged_text = joiner.join(b.text for b in boxes).strip()
                # 气泡覆盖整个矩形区域
                merged_box = _OcrBox(
                    text=merged_text,
                    bbox=(x, y, w, h),
                    conf=1.0,
                )
                log.info("[drag] merged text=%r", merged_text)
                self._safe_emit(self.ocr_finished, [merged_box])
                self._translate_boxes([merged_box])
            except Exception as e:
                log.exception("[drag] failed: %s", e)
                self._safe_emit(self.hide_preview_requested)
            finally:
                self._hover_active = False
                # 恢复 mouse_drag
                if self._mouse_drag is not None and not self._quitting:
                    self._mouse_drag.set_enabled(True)
                # 恢复 auto_hover（如果启用）
                if self._auto_hover is not None and self.config.auto_hover_enabled and not self._quitting:
                    self._auto_hover.reset_idle()
                    self._auto_hover.arm()

        threading.Thread(target=work, daemon=True).start()

    def _capture_and_process_at_cursor(self, pos, tag: str) -> None:
        """共用：取鼠标位置 → 截较大区域 OCR → 选鼠标最近的段落 → 翻译 → 显示。"""
        # 新翻译流程：重置 dismissed 标志，允许显示新结果
        self._overlay_dismissed = False
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        geo = screen.geometry()
        ratio = screen.devicePixelRatio()

        phys_origin_x = int(geo.x() * ratio)
        phys_origin_y = int(geo.y() * ratio)
        cursor_phys_x = int((pos.x() - geo.x()) * ratio) + phys_origin_x
        cursor_phys_y = int((pos.y() - geo.y()) * ratio) + phys_origin_y

        # 用较大的区域做 OCR，让 OCR 引擎找出所有文本框
        w, h = self.config.selection_region_size
        phys_w = int(geo.width() * ratio)
        phys_h = int(geo.height() * ratio)
        x = max(cursor_phys_x - w // 2, phys_origin_x)
        y = max(cursor_phys_y - h // 2, phys_origin_y)
        x = min(x, phys_origin_x + phys_w - w)
        y = min(y, phys_origin_y + phys_h - h)
        log.info("[%s] cursor @ (%d,%d) → OCR region %dx%d @ (%d,%d)",
                 tag, cursor_phys_x, cursor_phys_y, w, h, x, y)

        def work():
            try:
                if self._quitting:
                    return
                img = grab_region(x, y, w, h)
                if self._quitting:
                    return
                log.info("[%s] captured: %s", tag, img.size)
                engine = self.get_engine()
                all_boxes = engine.recognize(img, (x, y))
                if self._quitting:
                    return
                log.info("[%s] OCR: %d boxes (all)", tag, len(all_boxes))
                # 详细打印每个 box，便于调试
                for i, b in enumerate(all_boxes):
                    log.info("[%s]   box[%d] text=%r bbox=(%d,%d,%d,%d) center=(%d,%d)",
                             tag, i, b.text, b.x, b.y, b.w, b.h,
                             b.x + b.w // 2, b.y + b.h // 2)
                log.info("[%s] cursor phys @ (%d, %d)", tag, cursor_phys_x, cursor_phys_y)
                log.info("[%s] OCR region phys @ (%d, %d) - (%d, %d)",
                         tag, x, y, x + w, y + h)

                if not all_boxes:
                    log.info("[%s] no text found", tag)
                    self._safe_emit(self.ocr_finished, [])
                    self._safe_emit(self.translate_finished, [], [])
                    if tag == "auto-hover" and self._auto_hover is not None:
                        self._auto_hover.notify_success()
                        # 没找到文本：恢复 arm 但抑制 2 秒，避免反复 OCR 同一空白区域
                        self._auto_hover.arm()
                        self._auto_hover.suppress(2.0)
                    return

                # 选鼠标所在的段落
                from src.core.selector import select_paragraph
                para_indices, para_bbox = select_paragraph(
                    all_boxes, cursor_phys_x, cursor_phys_y,
                    self.config.paragraph_merge_gap
                )
                if not para_indices:
                    log.info("[%s] no paragraph selected", tag)
                    self._safe_emit(self.ocr_finished, [])
                    self._safe_emit(self.translate_finished, [], [])
                    if tag == "auto-hover" and self._auto_hover is not None:
                        self._auto_hover.arm()
                        self._auto_hover.suppress(2.0)
                    return
                selected_boxes = [all_boxes[i] for i in para_indices]
                log.info("[%s] selected paragraph: %d boxes, bbox=%s",
                         tag, len(selected_boxes), para_bbox)

                # 显示选中段落的高亮边框（让用户看清翻译哪段）
                self._show_selection_border(screen, geo, ratio, *para_bbox)

                # 合并段落内所有 box 为一个虚拟 box，整段翻译、只显示一个气泡
                from src.core.ocr_base import OcrBox as _OcrBox
                # 文本合并：英文用空格连接，中文直接连接（无空格更自然）
                has_ascii = any(ord(c) < 128 for b in selected_boxes for c in b.text)
                joiner = " " if has_ascii else ""
                merged_text = joiner.join(b.text for b in selected_boxes).strip()
                merged_box = _OcrBox(
                    text=merged_text,
                    bbox=para_bbox,
                    conf=1.0,
                )
                log.info("[%s] merged paragraph text=%r", tag, merged_text)

                self._safe_emit(self.ocr_finished, [merged_box])
                self._translate_boxes([merged_box])
                if tag == "auto-hover" and self._auto_hover is not None:
                    self._auto_hover.notify_success()
            except Exception as e:
                log.exception("[%s] failed: %s", tag, e)
                self._safe_emit(self.hide_preview_requested)
                if tag == "auto-hover" and self._auto_hover is not None:
                    self._auto_hover.notify_failure()
                    # 失败时恢复 arm，让用户可以再次触发
                    self._auto_hover.arm()
            finally:
                self._hover_active = False
                # 不在这里 arm；等 overlay 关闭后由 close_overlay 恢复

        threading.Thread(target=work, daemon=True).start()

    def _safe_emit(self, signal, *args) -> None:
        """安全 emit：退出时 Qt 对象可能已删除，捕获 RuntimeError 避免崩溃。"""
        if self._quitting:
            return
        try:
            signal.emit(*args)
        except RuntimeError:
            pass
        except Exception:
            pass

    def _show_selection_border(self, screen, geo, ratio, x, y, w, h) -> None:
        """显示选中段落的高亮边框（绿色，区别于翻译前的预览蓝色）。"""
        try:
            from src.core.preview_border import PreviewBorder
            if self._preview_border is not None:
                self._preview_border.close()
                self._preview_border = None
            self._preview_border = PreviewBorder()
            # 用绿色高亮表示"选中"
            self._preview_border.show_at(geo, ratio, x, y, w, h, color="#22c55e")
        except Exception as e:
            log.warning("selection border show failed: %s", e)

    def _show_preview_border(self, screen, geo, ratio, x, y, w, h) -> None:
        """显示蓝色边框矩形，标记即将翻译的区域。"""
        try:
            from src.core.preview_border import PreviewBorder
            # 关闭旧的预览
            if self._preview_border is not None:
                self._preview_border.close()
                self._preview_border = None
            self._preview_border = PreviewBorder()
            self._preview_border.show_at(geo, ratio, x, y, w, h)
        except Exception as e:
            log.warning("preview border show failed: %s", e)

    def _hide_preview_border(self) -> None:
        if self._preview_border is not None:
            try:
                self._preview_border.close()
            except Exception:
                pass
            self._preview_border = None

    def on_hover_released(self) -> None:
        """Ctrl+Shift 松开 → 手动模式直接关闭译文。"""
        if self.config.trigger_mode != "manual":
            return
        self.close_overlay()

    def _show_overlay(self, boxes: List[OcrBox], translations: List[str]) -> None:
        """翻译完成 → 显示透明覆盖窗口，并启动自动关闭计时。"""
        # 用户已主动关闭 overlay：丢弃正在进行的翻译结果
        if self._overlay_dismissed:
            log.info("overlay dismissed, skip showing translation result")
            return
        from src.core.overlay import OverlayWindow
        items = list(zip(boxes, translations))
        if not items:
            log.info("no items to show")
            return
        # 关闭旧 overlay
        if self._overlay is not None:
            self._overlay.close()
            self._overlay = None
        self._overlay = OverlayWindow(self.config)
        self._overlay.set_items(items)
        self._overlay.show_fullscreen()
        # 启用 Esc 监听（自定义 WH_KEYBOARD_LL 钩子，替代 keyboard 库的 Esc）
        self._enable_esc_monitor()
        # overlay 显示期间暂停 auto_hover，避免反复触发刷新计时
        if self._auto_hover is not None:
            self._auto_hover.disarm()
        # 启动自动关闭计时器
        self._start_overlay_display_timer()

    def _start_overlay_display_timer(self) -> None:
        """译文显示 N 毫秒后自动消失。"""
        # 取消已有的悬停关闭计时（如果还在）
        if self._hover_hide_timer is not None:
            self._hover_hide_timer.stop()
        # 取消已有显示计时
        if self._overlay_display_timer is not None:
            self._overlay_display_timer.stop()
        ms = self.config.overlay_display_ms
        if ms <= 0:
            return  # 0 = 不自动消失
        if self._overlay_display_timer is None:
            t = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self.close_overlay)
            self._overlay_display_timer = t
        self._overlay_display_timer.start(ms)
        log.info("overlay will auto-close in %dms", ms)

    def _on_selector_destroyed(self, *args) -> None:
        self._region_selector = None
        # 选区结束后恢复无感翻译
        if self._auto_hover is not None:
            self._auto_hover.arm()
        # 恢复拖动监听
        if self._mouse_drag is not None:
            self._mouse_drag.set_enabled(True)

    def _on_region_selected(self, phys_rect: QRect) -> None:
        log.info("region: %s", phys_rect)
        try:
            img = grab_region(
                phys_rect.x(), phys_rect.y(),
                phys_rect.width(), phys_rect.height(),
            )
            log.info("captured region: %s", img.size)
            self._process_image(img, (phys_rect.x(), phys_rect.y()))
        except Exception as e:
            log.exception("process region failed: %s", e)

    def _process_image(self, img, offset) -> None:
        """截图 → OCR → (后续 Phase 4: 翻译 → Phase 5: 覆盖)。"""
        # 重置 dismissed 标志，允许显示新结果
        self._overlay_dismissed = False
        def work():
            try:
                if self._quitting:
                    return
                engine = self.get_engine()
                boxes = engine.recognize(img, offset)
                if self._quitting:
                    return
                log.info("OCR: %d boxes (engine=%s)", len(boxes), engine.name)
                for b in boxes:
                    log.info("  %r @%s", b.text, b.bbox)
                self._safe_emit(self.ocr_finished, boxes)
                # Phase 4 接翻译
                self._translate_boxes(boxes)
            except Exception as e:
                log.exception("OCR failed: %s", e)

        threading.Thread(target=work, daemon=True).start()

    def _translate_boxes(self, boxes: List[OcrBox]) -> None:
        """对每个 OcrBox 的文本并发翻译。"""
        if not boxes:
            log.info("no boxes to translate")
            self._safe_emit(self.translate_finished, boxes, [])
            return

        def work():
            from concurrent.futures import ThreadPoolExecutor, as_completed
            from src.core.translator import translate, TranslationError

            translations: List[str] = [""] * len(boxes)

            def translate_one(idx: int, text: str):
                try:
                    r = translate(
                        text,
                        self.config.src_lang,
                        self.config.dest_lang,
                        engine=self.config.translator_engine,
                    )
                    return idx, r.text
                except TranslationError as e:
                    log.error("translate failed [%d] %r: %s", idx, text, e)
                    return idx, ""
                except Exception as e:
                    log.exception("translate unexpected [%d]: %s", idx, e)
                    return idx, ""

            with ThreadPoolExecutor(max_workers=5) as ex:
                futures = [
                    ex.submit(translate_one, i, b.text)
                    for i, b in enumerate(boxes)
                ]
                for f in as_completed(futures):
                    idx, text = f.result()
                    translations[idx] = text

            if self._quitting:
                return
            log.info("translated %d/%d boxes", sum(1 for t in translations if t), len(boxes))
            for b, t in zip(boxes, translations):
                log.info("  %r → %r", b.text, t)
            self._safe_emit(self.translate_finished, boxes, translations)

        threading.Thread(target=work, daemon=True).start()
