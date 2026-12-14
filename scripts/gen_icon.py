# -*- coding: utf-8 -*-
"""生成光枢应用图标：与网页左上角 .mark 同款的深炭圆角方 + 暖琥珀折框。

输出：
- assets/guangshu.ico     （多尺寸 Windows 图标，供 exe 资源与 Inno 安装包使用）
- shell/src/icon_64.rgba  （64x64 RGBA 原始像素，供 tao WindowBuilder::with_window_icon 嵌入）
"""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ICO_OUT = ROOT / "assets" / "guangshu.ico"
RGBA_OUT = ROOT / "shell" / "src" / "icon_64.rgba"

BG = (45, 45, 45, 255)        # #2d2d2d (--fg)
ACCENT = (232, 146, 60, 255)  # #e8923c (--accent)


def render_mark(size: int) -> Image.Image:
    """用 4 倍超采样抗锯齿绘制指定像素尺寸的光枢图标。"""
    scale = 4
    w = size * scale
    img = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = round(w * 0.04)
    radius = round(w * 0.25)
    draw.rounded_rectangle(
        [pad, pad, w - 1 - pad, w - 1 - pad],
        radius=radius,
        fill=BG,
    )

    # 暖琥珀开口折框（右缺口，对应 .mark::after）
    inset_l = round(w * 0.26)
    inset_t = round(w * 0.26)
    inset_r = round(w * 0.76)
    inset_b = round(w * 0.74)
    stroke = max(scale * 2, round(w * 0.11))
    r_in = max(2, round(w * 0.05))

    # 外轮廓填琥珀色，再挖空内部与右侧缺口，边缘比画线更干净锐利
    draw.rounded_rectangle(
        [inset_l, inset_t, inset_r, inset_b],
        radius=r_in,
        fill=ACCENT,
    )
    draw.rectangle(
        [inset_l + stroke, inset_t + stroke, inset_r + stroke, inset_b - stroke],
        fill=BG,
    )

    return img.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    ICO_OUT.parent.mkdir(parents=True, exist_ok=True)
    RGBA_OUT.parent.mkdir(parents=True, exist_ok=True)

    sizes = [16, 24, 32, 48, 64, 128, 256]
    imgs = [render_mark(s) for s in sizes]
    imgs[-1].save(
        ICO_OUT,
        format="ICO",
        sizes=[(s, s) for s in sizes],
        append_images=imgs[:-1],
    )

    img64 = render_mark(64)
    raw = img64.tobytes("raw", "RGBA")
    assert len(raw) == 64 * 64 * 4
    RGBA_OUT.write_bytes(raw)
    print(f"generated {ICO_OUT} ({ICO_OUT.stat().st_size} B)")
    print(f"generated {RGBA_OUT} ({len(raw)} B)")


if __name__ == "__main__":
    main()
