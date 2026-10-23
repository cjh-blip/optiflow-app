"""叠加核对图的 PNG 版（原生窗口用）。

几何计算**复用 overlay.py**（同目录导入），只换渲染后端：SVG 是给浏览器看的，
原生窗口显示不了，用 PIL 直接画成 PNG 贴进窗口。两份渲染共用同一套投影与取值规则，
避免「网页版对了、窗口版错了」这种漂移。

用法：python overlay_png.py --dxf <布局图.dxf> --ir <ir.json> --out <out.png> [--lum <灯具图.dxf>] [--width 1100]
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import overlay as OV                      # noqa: E402  同目录：只复用它的读图与选房间逻辑
from PIL import Image, ImageDraw, ImageFont


def _font(size: int):
    for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dxf", required=True)
    ap.add_argument("--ir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--lum", default=None)
    ap.add_argument("--width", type=int, default=1100)
    a = ap.parse_args()

    ents = OV.read_dxf_entities(Path(a.dxf))
    if a.lum:
        ents += OV.read_dxf_entities(Path(a.lum))

    ir = json.loads(Path(a.ir).read_text(encoding="utf-8"))
    spaces = ((ir.get("storeys") or [{}])[0].get("spaces")) or []
    room = OV.pick_room(ir)
    room_poly = [(p[0], p[1]) for p in (room or {}).get("polygon", [])]
    furns = [s for s in spaces if str(s.get("name", "")).startswith("家具_")]

    xs = [p[0] for p in room_poly] or [0.0, 10.0]
    ys = [p[1] for p in room_poly] or [0.0, 10.0]
    x0, x1, y0, y1 = min(xs) - 0.4, max(xs) + 0.4, min(ys) - 0.4, max(ys) + 0.4

    width = max(420, int(a.width))
    scale = (width - 2 * OV.PAD) / max(1e-6, (x1 - x0))
    height = int((y1 - y0) * scale + 2 * OV.PAD + 26)

    def P(x, y):
        return (OV.PAD + (x - x0) * scale, OV.PAD + 26 + (y1 - y) * scale)

    img = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(img, "RGBA")

    n_line = 0
    for e in ents:
        if e[0] == "LINE":
            _, ax, ay, bx, by = e
            d.line([P(ax / OV.CM, ay / OV.CM), P(bx / OV.CM, by / OV.CM)], fill=(201, 209, 217), width=1)
            n_line += 1
        elif e[0] == "ARC":
            _, cx, cy, r, a0, a1 = e
            steps = max(6, int(abs(a1 - a0) / 6) + 2)          # 折线近似圆弧，用于肉眼核对足够
            pts = [P((cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / steps))) / OV.CM,
                     (cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / steps))) / OV.CM)
                   for i in range(steps + 1)]
            d.line(pts, fill=(201, 209, 217), width=1)
            n_line += 1

    if len(room_poly) >= 3:
        d.polygon([P(x, y) for x, y in room_poly], fill=(29, 78, 216, 18), outline=(29, 78, 216))
    for f in furns:
        poly = [(p[0], p[1]) for p in f.get("polygon", [])]
        if len(poly) < 3:
            continue
        d.polygon([P(x, y) for x, y in poly], fill=(180, 83, 9, 46), outline=(180, 83, 9))

    d.text((OV.PAD, OV.PAD - 14),
           f"生成物轮廓（蓝=房间 / 橙=家具候选 {len(furns)} 块）叠加在图纸线条（浅灰 {n_line} 条）上 —— 重合即对",
           fill=(15, 23, 42), font=_font(13))

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    img.save(a.out, "PNG")
    print(json.dumps({"ok": True, "out": str(a.out), "lines": n_line, "furniture": len(furns),
                      "room_points": len(room_poly), "room_name": (room or {}).get("name")},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
