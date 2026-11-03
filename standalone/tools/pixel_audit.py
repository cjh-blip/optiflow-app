# -*- coding: utf-8 -*-
"""像素审计（design.md §10 的机器可验项）：把截图里的实际颜色对回 token 表。

用法：
    python tools/pixel_audit.py <截图.png> [--min 1500]

判据：面积超过阈值的纯色块，必须能对回 design.md §1 的 token；
对不上的会打印 hex + 面积 + bbox —— 那基本就是 ttk 主题灰、tk 默认 bd 斜面这类"漏网"。

图纸（核对图）例外：design.md §1 已冻结图纸色，三层半透明填充叠在白底上会生成两个
混合色，那是图本身，不是界面配色 —— 单列在 DRAWING_BLENDS 里，不计入"表外"。
图纸色若被人改动，这两个值就对不上、会重新出现在表外清单里，这是想要的行为。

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
    app_tk.ACCENT_DEEP: "ACCENT_DEEP",
    app_tk.TINT: "TINT",
    app_tk.SURFACE: "SURFACE",
    app_tk.BORDER: "BORDER",
    app_tk.BORDER_STRONG: "BORDER_STRONG",
    app_tk.BTN_SECONDARY: "BTN_SECONDARY",
    app_tk.OK: "OK",
    app_tk.WARN: "WARN",
    app_tk.ERROR: "ERROR",
    "#ffffff": "WHITE(canvas)",          # 核对图画布，允许与 SURFACE 同值
}

# 图纸混合色（design.md §1「图纸不属于本条所管」）：半透明填充叠在白底上的实测值。
# 房间 #1d4ed8 @6%、家具 #b45309 @18% —— 这两色冻结在 tools/overlay.py，不在品牌表里。
DRAWING_BLENDS = {
    "#f2f5fd": "图纸·房间填充",
    "#e6d7d1": "图纸·家具填充",
}

# 派生色：token 按 §6 的规定叠出来的，不是新颜色。
# 禁用态 = btn-secondary #f0ede7 以 opacity:.5 压白底 → #f8f6f4。
DERIVED = {
    "#f8f6f4": "派生·禁用按钮(50%叠白)",
}

KNOWN = {**DRAWING_BLENDS, **DERIVED}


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
        tag = TOKENS.get(hexs(c)) or KNOWN.get(hexs(c)) or "** 表外 **"
        print(f"  {hexs(c)}  {n:>8}px {n / (w * h) * 100:>5.2f}%  {tag}")

    print(f"\n== 面积 >{min_area}px 且不在 token 表内的颜色 ==")
    bad = 0
    for c, n in cnt.most_common():
        if n < min_area:
            break
        if hexs(c) in TOKENS or hexs(c) in KNOWN:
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

    print("\n== 图纸混合色（设计稿冻结，不计入表外）==")
    for hv, name in DRAWING_BLENDS.items():
        c = tuple(int(hv[i:i + 2], 16) for i in (1, 3, 5))
        print(f"  {name:<14} {hv}  {cnt.get(c, 0):>8}px")
    print("\n== 派生色（token 按规则叠出来，不计入表外）==")
    for hv, name in DERIVED.items():
        c = tuple(int(hv[i:i + 2], 16) for i in (1, 3, 5))
        print(f"  {name:<22} {hv}  {cnt.get(c, 0):>8}px")
    print("\n== token 是否真的出现在画面里 ==")
    for hv, name in TOKENS.items():
        c = tuple(int(hv[i:i + 2], 16) for i in (1, 3, 5))
        print(f"  {name:<14} {hv}  {cnt.get(c, 0):>8}px")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
