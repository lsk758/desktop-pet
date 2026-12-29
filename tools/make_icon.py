# -*- coding: utf-8 -*-
"""用 idle 帧生成多尺寸 exe 图标 assets/icon.ico（需要 pillow）。"""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "frames" / "idle.png"
OUT = ROOT / "assets" / "icon.ico"

img = Image.open(SRC).convert("RGBA")
# 裁掉透明边，让图标主体更饱满
bbox = img.getbbox()
if bbox:
    img = img.crop(bbox)
side = max(img.width, img.height)
canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
canvas.alpha_composite(img, ((side - img.width) // 2, (side - img.height) // 2))
canvas = canvas.resize((256, 256), Image.LANCZOS)
canvas.save(OUT, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
print("icon written:", OUT)
