# -*- coding: utf-8 -*-
"""把小卡尺机器人白色底原图批量处理成透明底桌宠序列帧。

处理流程：
1. 从图片四边做连通域泛洪，识别与边缘连通的纯白背景（不会误伤角色身上的白色外壳）
2. 边缘轻微内缩 + 羽化，去掉白边
3. 所有帧使用同一缩放比例，按脚底基线对齐到统一画布，避免动作切换时角色忽大忽小
4. 输出 256x256 透明 PNG 到 assets/frames
"""
from __future__ import annotations

import json
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "source"
OUT = ROOT / "assets" / "frames"

FRAMES = ["idle", "blink", "walk1", "walk2", "sleep", "happy", "drag"]
CANVAS = 256          # 输出画布尺寸（显示为 128 逻辑像素时正好 2x 清晰）
PADDING = 6           # 画布内边距
WHITE_MIN = 236       # 三通道都 >= 该值视为“白”
SAT_MAX = 16          # 且三通道最大差值 <= 该值，视为“无彩色”


def background_mask(rgb: np.ndarray) -> np.ndarray:
    """返回与四边连通的近白背景掩码（True=背景）。"""
    h, w, _ = rgb.shape
    minc = rgb.min(axis=2)
    maxc = rgb.max(axis=2)
    cand = (minc >= WHITE_MIN) & ((maxc - minc) <= SAT_MAX)

    bg = np.zeros((h, w), dtype=bool)
    dq: deque[tuple[int, int]] = deque()

    def push(y: int, x: int) -> None:
        if cand[y, x] and not bg[y, x]:
            bg[y, x] = True
            dq.append((y, x))

    for x in range(w):
        push(0, x)
        push(h - 1, x)
    for y in range(h):
        push(y, 0)
        push(y, w - 1)

    while dq:
        y, x = dq.popleft()
        if y > 0:
            push(y - 1, x)
        if y + 1 < h:
            push(y + 1, x)
        if x > 0:
            push(y, x - 1)
        if x + 1 < w:
            push(y, x + 1)
    return bg


def load_on_white(path: Path) -> Image.Image:
    """统一转成白底 RGB：本身带透明通道的图先合成到白底，避免透明区变黑被误判。"""
    im = Image.open(path)
    if im.mode == "RGBA" or "transparency" in im.info:
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im)
    return im.convert("RGB")


def head_width(alpha: Image.Image, box: tuple[int, int, int, int]) -> int:
    """取主体上部 55% 区域里“同一行最长连续不透明段”的最大值作为头部宽度。

    用最长连续段而不是整行跨度，可以避开举高手臂的帧（手在两侧，中间仍是头部）。
    """
    x0, y0, x1, y1 = box
    h = y1 - y0
    top = alpha.crop((x0, y0, x1, y0 + max(1, int(h * 0.55))))
    arr = np.asarray(top) > 128
    best = 0
    for row in arr:
        run = 0
        for v in row:
            if v:
                run += 1
                if run > best:
                    best = run
            else:
                run = 0
    return int(best)


def cutout(path: Path) -> Image.Image:
    img = load_on_white(path)
    rgb = np.asarray(img)
    bg = background_mask(rgb)

    alpha = np.where(bg, 0, 255).astype(np.uint8)
    alpha_img = Image.fromarray(alpha, mode="L")
    # 向内收缩 1px 去掉抗锯齿白边，再轻微羽化让轮廓柔和
    alpha_img = alpha_img.filter(ImageFilter.MinFilter(3))
    alpha_img = alpha_img.filter(ImageFilter.GaussianBlur(0.8))
    # 透明度拉回硬边，避免半透明灰边
    a = np.asarray(alpha_img).astype(np.float32)
    a = np.clip((a - 40) / (215 - 40), 0, 1) * 255
    alpha_img = Image.fromarray(a.astype(np.uint8), mode="L")

    out = img.convert("RGBA")
    out.putalpha(alpha_img)
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cut: dict[str, Image.Image] = {}
    boxes: dict[str, tuple[int, int, int, int]] = {}
    for name in FRAMES:
        im = cutout(SRC / f"{name}.png")
        box = im.getchannel("A").point(lambda v: 255 if v > 32 else 0).getbbox()
        assert box is not None, f"{name} 抠图后为空"
        cut[name] = im
        boxes[name] = box

    # 统一体型：以“头部宽度”为基准，各帧缩放到相同的头宽；
    # 同时保证每帧完整落在画布内（留出 PADDING）。
    heads = {n: head_width(cut[n].getchannel("A"), boxes[n]) for n in FRAMES}
    limit = CANVAS - PADDING * 2
    target_head = min(
        limit * heads[n] / max(boxes[n][2] - boxes[n][0], boxes[n][3] - boxes[n][1])
        for n in FRAMES
    )

    meta = {"canvas": CANVAS, "target_head": round(target_head, 1), "frames": {}}
    for name in FRAMES:
        x0, y0, x1, y1 = boxes[name]
        scale = target_head / heads[name]
        crop = cut[name].crop((x0, y0, x1, y1))
        nw, nh = max(1, round(crop.width * scale)), max(1, round(crop.height * scale))
        nw, nh = min(nw, limit), min(nh, limit)
        crop = crop.resize((nw, nh), Image.LANCZOS)

        canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
        # 水平居中，脚底（内容底部）对齐到画布底部基线
        px = (CANVAS - nw) // 2
        py = CANVAS - PADDING - nh
        canvas.alpha_composite(crop, (px, py))
        canvas.save(OUT / f"{name}.png")
        meta["frames"][name] = {
            "size": [nw, nh],
            "pos": [px, py],
            "scale": round(scale, 4),
            "head_src": heads[name],
        }

    (OUT / "frames.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("done", json.dumps(meta, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
