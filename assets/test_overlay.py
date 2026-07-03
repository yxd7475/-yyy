"""端到端测试：截屏 → OCR → 翻译 → 显示透明覆盖 → 截图验证。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QGuiApplication

QApplication.setHighDpiScaleFactorRoundingPolicy(
    Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
)

app = QApplication(sys.argv)
app.setQuitOnLastWindowClosed(False)

from src.config import Config
from src.controller import TranslationController
from src.core.capture import grab_region, grab_full_screen

cfg = Config.load()
print(f"config: ocr={cfg.ocr_engine} translator={cfg.translator_engine} {cfg.src_lang}->{cfg.dest_lang}")
ctrl = TranslationController(cfg)

# 等几秒后截图
def step_capture():
    print("step 1: capture screen region (600x300 @ center)...")
    # 截取屏幕中央 600x300
    screen = QGuiApplication.primaryScreen().geometry()
    cx, cy = screen.width() // 2, screen.height() // 2
    x, y, w, h = cx - 300, cy - 150, 600, 300
    img = grab_region(x, y, w, h)
    print(f"  captured: {img.size}")
    print("step 2: OCR + translate (async)...")
    ctrl._process_image(img, (x, y))

def step_verify():
    print("step 3: verify overlay shown — capture full screen...")
    full = grab_full_screen()
    full.save("assets/debug_overlay_result.png")
    print(f"  saved assets/debug_overlay_result.png ({full.size})")

def step_quit():
    print("step 4: closing overlay & quitting...")
    ctrl.close_overlay()
    app.quit()

ctrl.translate_finished.connect(lambda boxes, trans: print(f"  translated {len(boxes)} boxes"))

# 1 秒后开始截图 (让 Qt 事件循环起来)
QTimer.singleShot(1000, step_capture)
# 8 秒后截图验证 overlay
QTimer.singleShot(8000, step_verify)
# 10 秒后关闭
QTimer.singleShot(10000, step_quit)

print("starting app, will run pipeline in 1s...")
app.exec()
