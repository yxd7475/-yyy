"""生成测试图片，含英文和中文文字。"""
from PIL import Image, ImageDraw, ImageFont
import sys


def make_test_image(path="assets/test_text.png") -> None:
    img = Image.new("RGB", (800, 400), "white")
    d = ImageDraw.Draw(img)
    # 英文
    try:
        font_en = ImageFont.truetype("arial.ttf", 32)
    except Exception:
        font_en = ImageFont.load_default()
    d.text((40, 40), "Hello World", fill="black", font=font_en)
    d.text((40, 100), "Glass Translator", fill="black", font=font_en)
    d.text((40, 160), "This is a test", fill="black", font=font_en)
    # 中文
    try:
        font_zh = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 32)
    except Exception:
        font_zh = font_en
    d.text((40, 240), "你好世界", fill="black", font=font_zh)
    d.text((40, 300), "透明玻璃翻译", fill="black", font=font_zh)
    img.save(path)
    print(f"saved {path}, size={img.size}")


if __name__ == "__main__":
    make_test_image(sys.argv[1] if len(sys.argv) > 1 else "assets/test_text.png")
