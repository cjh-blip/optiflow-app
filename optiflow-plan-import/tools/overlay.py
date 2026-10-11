"""生成「生成物轮廓 vs 图纸线条」的叠加核对图（SVG）。

要点：
- **只用标准库**读 DXF（不依赖 ezdxf）。DXF 是文本格式，只取 ENTITIES 段里的 LINE / ARC。
- 图纸坐标单位是 cm（ParseConfig.units=cm），转米后画。
- SVG 的 y 轴向下，所以要翻 y。
- 输出：浅灰=图纸线条，蓝=房间轮廓，橙=家具轮廓（半透明填充）。

用法：python overlay.py --dxf <布局图.dxf> --ir <ir.json> --out <out.svg> [--lum <灯具图.dxf>]
"""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

CM = 100.0          # 图纸单位 cm → m
SCALE = 78.0        # px / m
PAD = 56.0


def read_dxf_entities(path: Path):
    """极简 DXF 读取：返回 [('LINE', ax, ay, bx, by), ('ARC', cx, cy, r, a0, a1)]，单位 cm。"""
    out, cur, in_entities = [], {}, False
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return out
    for raw in text.splitlines():
        line = raw.strip()
        if line == "ENTITIES":
            in_entities = True
            continue
        if not in_entities:
            continue
        if line == "0":
            cur["__next_is_zero"] = True
            continue
        # 成对读：行首是组码，下一行是值
        if not re.fullmatch(r"-?\d+", line):
            continue
        cur.setdefault("__codes", []).append(line)
    # 上面的极简扫描不够稳，改用规范的成对读法
    codes = []
    lines = [l.rstrip("\n") for l in text.splitlines()]
    i = 0
    while i + 1 < len(lines):
        c, v = lines[i].strip(), lines[i + 1].strip()
        if re.fullmatch(r"-?\d+", c):
            codes.append((int(c), v))
            i += 2
        else:
            i += 1

    in_ent = False
    ent_type, buf = None, {}
    for c, v in codes:
        if c == 0:
            if ent_type == "LINE" and all(k in buf for k in (10, 20, 11, 21)):
                out.append(("LINE", buf[10], buf[20], buf[11], buf[21]))
            elif ent_type == "ARC" and all(k in buf for k in (10, 20, 40)):
                out.append(("ARC", buf[10], buf[20], buf[40], buf.get(50, 0.0), buf.get(51, 360.0)))
            ent_type, buf = (v or None), {}
            if v == "ENDSEC":
                in_ent = False
            continue
        if c in (10, 20, 11, 21, 40, 50, 51) and ent_type in ("LINE", "ARC"):
            try:
                buf[c] = float(v)
            except ValueError:
                pass
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dxf", required=True)
    ap.add_argument("--ir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--lum", default=None)
    a = ap.parse_args()

    ents = read_dxf_entities(Path(a.dxf))
    if a.lum:
        ents += read_dxf_entities(Path(a.lum))

    ir = json.loads(Path(a.ir).read_text(encoding="utf-8"))
    spaces = (ir.get("storeys") or [{}])[0].get("spaces") or []
    room = next((s for s in spaces if (s.get("luminaires") or [])), None) or (spaces[0] if spaces else None)
    room_poly = [(p[0], p[1]) for p in (room or {}).get("polygon", [])]
    furns = [s for s in spaces if str(s.get("name", "")).startswith("家具_")]

    xs = [p[0] for p in room_poly] or [0.0, 11.9]
    ys = [p[1] for p in room_poly] or [0.0, 8.78]
    x0, x1, y0, y1 = min(xs) - 0.4, max(xs) + 0.4, min(ys) - 0.4, max(ys) + 0.4

    cw = (x1 - x0) * SCALE + 2 * PAD
    ch = (y1 - y0) * SCALE + 2 * PAD + 26

    def P(x, y):
        return (PAD + (x - x0) * SCALE, PAD + 26 + (y1 - y) * SCALE)

    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {cw:.0f} {ch:.0f}" '
         f'font-family="Segoe UI, Microsoft YaHei, sans-serif">',
         f'<rect width="{cw:.0f}" height="{ch:.0f}" fill="#ffffff"/>']

    n_line = 0
    for e in ents:
        if e[0] == "LINE":
            _, ax, ay, bx, by = e
            p, q = P(ax / CM, ay / CM), P(bx / CM, by / CM)
            o.append(f'<line x1="{p[0]:.1f}" y1="{p[1]:.1f}" x2="{q[0]:.1f}" y2="{q[1]:.1f}" '
                     f'stroke="#c9d1d9" stroke-width="1.1"/>')
            n_line += 1
        elif e[0] == "ARC":
            _, cx, cy, r, a0, a1 = e
            rp = r / CM * SCALE
            s = P((cx + r * math.cos(math.radians(a0))) / CM, (cy + r * math.sin(math.radians(a0))) / CM)
            t = P((cx + r * math.cos(math.radians(a1))) / CM, (cy + r * math.sin(math.radians(a1))) / CM)
            large = 1 if (a1 - a0) % 360 > 180 else 0
            o.append(f'<path d="M {s[0]:.1f} {s[1]:.1f} A {rp:.1f} {rp:.1f} 0 {large} 0 {t[0]:.1f} {t[1]:.1f}" '
                     f'fill="none" stroke="#c9d1d9" stroke-width="1.1"/>')
            n_line += 1

    if room_poly:
        pts = " ".join(f"{P(x, y)[0]:.1f},{P(x, y)[1]:.1f}" for x, y in room_poly)
        o.append(f'<polygon points="{pts}" fill="#1d4ed8" fill-opacity="0.06" stroke="#1d4ed8" stroke-width="1.8"/>')
    for f in furns:
        poly = [(p[0], p[1]) for p in f.get("polygon", [])]
        if len(poly) < 3:
            continue
        pts = " ".join(f"{P(x, y)[0]:.1f},{P(x, y)[1]:.1f}" for x, y in poly)
        o.append(f'<polygon points="{pts}" fill="#b45309" fill-opacity="0.18" stroke="#b45309" stroke-width="1.2"/>')

    o.append(f'<text x="{PAD:.0f}" y="{PAD - 12:.0f}" font-size="13" fill="#0f172a">'
             f'生成物轮廓（蓝=房间 / 橙=家具 {len(furns)} 块）叠加在图纸线条（浅灰 {n_line} 条）上 —— 重合即对</text>')
    o.append("</svg>")

    Path(a.out).write_text("\n".join(o), encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(a.out), "lines": n_line, "furniture": len(furns),
                      "room_points": len(room_poly)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
