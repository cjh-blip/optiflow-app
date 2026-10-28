# -*- coding: utf-8 -*-
"""像素审计（design.md §10 的机器可验项）：把截图里的实际颜色对回 token 表。

用法：
    python tools/pixel_audit.py <截图.png> [--min 1500]

判据：面积超过阈值的纯色块，必须能对回 design.md §1 的 token；
对不上的会打印 hex + 面积 + bbox —— 那基本就是 ttk 主题灰、tk 默认 bd 斜面这类"漏网"。

为什么不能只遍历控件属性：ttk 控件的主题色、tk 控件的默认 bd/relief 都不出现在
widget.cget() 的 option 表里，属性遍历天生看不见它们。
"""
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import app_tk  # noqa: E402

TOKENS = {
    app_tk.BG: "BG",
    app_tk.FG: "FG",
    app_tk.MUTED: "MUTED",
    app_tk.ACCENT: "ACCENT",
    app_tk.SURFACE: "SURFACE",
    app_tk.BORDER: "BORDER",
    app_tk.BORDER_STRONG: "BORDER_STRONG",
    app_tk.BTN_SECONDARY: "BTN_SECONDARY",
    app_tk.OK: "OK",
    app_tk.WARN: "WARN",
    app_tk.ERROR: "ERROR",
    "#ffffff": "WHITE(canvas)",          # 核对图画布，允许与 SURFACE 同值
}


def hexs(c):
    return f"#{c[0]:02x}{c[1]:02x}{c[2]:02x}"


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print("用法: python tools/pixel_audit.py <截图.png> [--min 1500]")
        return 2
    path = Path(args[0])
    min_area = 1500
    for a in sys.argv[1:]:
        if a.startswith("--min="):
            min_area = int(a.split("=", 1)[1])
    im = Image.open(path).convert("RGB")
    a = np.asarray(im)
    h, w, _ = a.shape
    print(f"图 {path.name}  {w}x{h}")

    cnt = Counter(map(tuple, a.reshape(-1, 3)))
    print("\n== 面积最大的 10 个颜色 ==")
    for c, n in cnt.most_common(10):
        tag = TOKENS.get(hexs(c), "** 表外 **")
        print(f"  {hexs(c)}  {n:>8}px {n / (w * h) * 100:>5.2f}%  {tag}")

    print(f"\n== 面积 >{min_area}px 且不在 token 表内的颜色 ==")
    bad = 0
    for c, n in cnt.most_common():
        if n < min_area:
            break
        if hexs(c) in TOKENS:
            continue
        m = np.all(a == np.array(c), axis=2)
        ys, xs = np.where(m)
        print(f"  {hexs(c)}  {n:>7}px  bbox x[{xs.min()},{xs.max()}] y[{ys.min()},{ys.max()}]")
        bad += 1
        if bad >= 15:
            print("  ...（只列前 15）")
            break
    if not bad:
        print("  （无：所有大色块都能对回 §1 token）")

    print("\n== token 是否真的出现在画面里 ==")
    for hv, name in TOKENS.items():
        c = tuple(int(hv[i:i + 2], 16) for i in (1, 3, 5))
        print(f"  {name:<14} {hv}  {cnt.get(c, 0):>8}px")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
