"""生成「生成物轮廓 vs 图纸线条」的叠加核对图（SVG）。

要点：
- **只用标准库**读 DXF（不依赖 ezdxf）。规范成对读组码，**只收 ENTITIES 段内**的
  LINE / LWPOLYLINE / ARC（块定义（BLOCKS）里的图元是块内局部坐标，混进来会让底图错位）。
- 图纸坐标单位 cm（ParseConfig.units=cm），转米后画；SVG 的 y 轴向下，所以要翻 y。
- 房间选择规则与 App 里 `roomOf()` **保持一致**：先取带灯的空间，否则取轮廓点最多的。
- 输出：浅灰=图纸线条，蓝=房间轮廓，橙=家具轮廓（半透明填充）。

用法：python overlay.py --dxf <布局图.dxf> --ir <ir.json> --out <out.svg> [--lum <灯具图.dxf>]
"""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

CM = 100.0          # cm → m
SCALE = 78.0        # px / m
PAD = 56.0
MARGIN_M = 0.4      # 房间外扩（米）：留一点墙厚/门洞的余地，又不会把整张图框拉进来
GEO_CODES = (10, 20, 11, 21, 40, 50, 51)


def _emit(out, ent, buf, poly):
    if ent == "LINE" and all(k in buf for k in (10, 20, 11, 21)):
        out.append(("LINE", buf[10], buf[20], buf[11], buf[21]))
    elif ent == "ARC" and all(k in buf for k in (10, 20, 40)):
        out.append(("ARC", buf[10], buf[20], buf[40], buf.get(50, 0.0), buf.get(51, 360.0)))
    elif ent == "LWPOLYLINE" and len(poly) >= 2:
        for a, b in zip(poly, poly[1:]):
            out.append(("LINE", a[0], a[1], b[0], b[1]))


def read_dxf_entities(path: Path):
    """只收 ENTITIES 段内的几何，返回 [('LINE', ax, ay, bx, by) | ('ARC', cx, cy, r, a0, a1)]，单位 cm。"""
    out = []
    try:
        lines = [ln.rstrip("\r\n") for ln in path.read_text(encoding="utf-8", errors="ignore").splitlines()]
    except OSError:
        return out

    codes = []
    i = 0
    while i + 1 < len(lines):
        c = lines[i].strip()
        if re.fullmatch(r"-?\d+", c):
            codes.append((int(c), lines[i + 1].strip()))
            i += 2
        else:
            i += 1

    section, ent, buf, poly = None, None, {}, []
    for c, v in codes:
        if c == 0:
            _emit(out, ent, buf, poly)
            ent, buf, poly = (v or None), {}, []
            if v in ("SECTION", "ENDSEC"):
                section = None
            continue
        if c == 2 and ent == "SECTION":
            section = v
            continue
        if v == "ENDSEC":
            section = None
            continue
        if section != "ENTITIES":
            continue
        if ent in ("LINE", "ARC") and c in GEO_CODES:
            try:
                buf[c] = float(v)
            except ValueError:
                pass
        elif ent == "LWPOLYLINE":
            if c == 10:
                poly.append([0.0, 0.0])
                try:
                    poly[-1][0] = float(v)
                except ValueError:
                    pass
            elif c == 20 and poly:
                try:
                    poly[-1][1] = float(v)
                except ValueError:
                    pass
    _emit(out, ent, buf, poly)
    return out


def pick_room(ir):
    """与 App 的 roomOf() 同规则：先带灯的空间，否则轮廓点最多的。"""
    spaces = ((ir.get("storeys") or [{}])[0].get("spaces")) or []
    for s in spaces:
        if (s.get("luminaires") or []):
            return s
    return max(spaces, key=lambda s: len(s.get("polygon") or []), default=None)


def viewport(room_poly):
    """画布范围（米）：房间包围盒 + MARGIN_M。

    画布**只认房间**，不认图纸线条——一张图里常有图框、轴线、标注引线跑到几十米外，
    按全图取范围会把房间压成一个点。范围外的线条由 clip_line 裁掉。
    """
    xs = [p[0] for p in room_poly] or [0.0, 10.0]
    ys = [p[1] for p in room_poly] or [0.0, 10.0]
    return (min(xs) - MARGIN_M, max(xs) + MARGIN_M,
            min(ys) - MARGIN_M, max(ys) + MARGIN_M)


def clip_line(ax, ay, bx, by, box):
    """Liang–Barsky：把线段裁到 box=(x0,x1,y0,y1) 内，入参出参都是米。

    完全在外返回 None。裁而不是整条丢——贴着画布边的墙线要延伸到边，
    整条丢会让画面出现半截墙。
    """
    x0, x1, y0, y1 = box
    dx, dy = bx - ax, by - ay
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
        if p == 0.0:
            if q < 0.0:                       # 平行且在边界外
                return None
            continue
        t = q / p
        if p < 0.0:
            if t > t1:
                return None
            t0 = max(t0, t)
        else:
            if t < t0:
                return None
            t1 = min(t1, t)
    if t0 > t1:
        return None
    return (ax + t0 * dx, ay + t0 * dy, ax + t1 * dx, ay + t1 * dy)


def arc_hits(cx, cy, r, box):
    """圆弧的包围盒是否与画布相交（不做角度裁剪，整条留着即可——画布外的部分看不见）。"""
    x0, x1, y0, y1 = box
    return not (cx + r < x0 or cx - r > x1 or cy + r < y0 or cy - r > y1)


def lamp_points(room):
    """灯位（米）。IR 里 luminaires 是 [{x,y,z,...}]，z 不参与平面图。"""
    out = []
    for lum in (room or {}).get("luminaires") or []:
        try:
            out.append((float(lum["x"]), float(lum["y"])))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def lamp_records(room):
    """灯位记录（米）：x / y，z 有就带上（None 表示 IR 没给）。
    型号/光通量这类字段 IR 里没有就是没有——不编，界面上也不显示空壳。"""
    out = []
    for lum in (room or {}).get("luminaires") or []:
        try:
            rec = {"x": float(lum["x"]), "y": float(lum["y"])}
        except (KeyError, TypeError, ValueError):
            continue
        try:
            rec["z"] = float(lum["z"])
        except (KeyError, TypeError, ValueError):
            rec["z"] = None
        out.append(rec)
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
    spaces = ((ir.get("storeys") or [{}])[0].get("spaces")) or []
    room = pick_room(ir)
    room_poly = [(p[0], p[1]) for p in (room or {}).get("polygon", [])]
    furns = [s for s in spaces if str(s.get("name", "")).startswith("家具_")]
    lamp_meta = lamp_records(room)
    lamps = [(r["x"], r["y"]) for r in lamp_meta]

    box = viewport(room_poly)
    x0, x1, y0, y1 = box
    cw = (x1 - x0) * SCALE + 2 * PAD
    ch = (y1 - y0) * SCALE + 2 * PAD + 26

    def P(x, y):
        return (PAD + (x - x0) * SCALE, PAD + 26 + (y1 - y) * SCALE)

    # 分组只为「图层开关」服务（0.9 B）：底图 / 房间 / 家具 / 灯位。
    # 颜色、线宽、绘制顺序一律不动 —— design.md §1 冻结了图纸色，改色等于改图例。
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {cw:.0f} {ch:.0f}" '
         f'font-family="Segoe UI, Microsoft YaHei, sans-serif">',
         f'<rect width="{cw:.0f}" height="{ch:.0f}" fill="#ffffff"/>',
         '<g class="gs-base">']

    n_line, n_out = 0, 0
    for e in ents:
        if e[0] == "LINE":
            _, ax, ay, bx, by = e
            seg = clip_line(ax / CM, ay / CM, bx / CM, by / CM, box)
            if seg is None:
                n_out += 1
                continue
            p, q = P(seg[0], seg[1]), P(seg[2], seg[3])
            o.append(f'<line x1="{p[0]:.1f}" y1="{p[1]:.1f}" x2="{q[0]:.1f}" y2="{q[1]:.1f}" '
                     f'stroke="#c9d1d9" stroke-width="1.1"/>')
            n_line += 1
        elif e[0] == "ARC":
            _, cx, cy, r, a0, a1 = e
            if not arc_hits(cx / CM, cy / CM, r / CM, box):
                n_out += 1
                continue
            rp = r / CM * SCALE
            s = P((cx + r * math.cos(math.radians(a0))) / CM, (cy + r * math.sin(math.radians(a0))) / CM)
            t = P((cx + r * math.cos(math.radians(a1))) / CM, (cy + r * math.sin(math.radians(a1))) / CM)
            large = 1 if (a1 - a0) % 360 > 180 else 0
            o.append(f'<path d="M {s[0]:.1f} {s[1]:.1f} A {rp:.1f} {rp:.1f} 0 {large} 0 {t[0]:.1f} {t[1]:.1f}" '
                     f'fill="none" stroke="#c9d1d9" stroke-width="1.1"/>')
            n_line += 1

    o.append('</g>')
    o.append('<g class="gs-room">')
    if room_poly:
        pts = " ".join(f"{P(x, y)[0]:.1f},{P(x, y)[1]:.1f}" for x, y in room_poly)
        o.append(f'<polygon points="{pts}" fill="#1d4ed8" fill-opacity="0.06" stroke="#1d4ed8" stroke-width="1.8"/>')
    o.append('</g>')
    o.append('<g class="gs-furn">')
    for f in furns:
        poly = [(p[0], p[1]) for p in f.get("polygon", [])]
        if len(poly) < 3:
            continue
        pts = " ".join(f"{P(x, y)[0]:.1f},{P(x, y)[1]:.1f}" for x, y in poly)
        o.append(f'<polygon points="{pts}" fill="#b45309" fill-opacity="0.18" stroke="#b45309" stroke-width="1.2"/>')
    o.append('</g>')

    # 灯位最后画：核对图不画灯，「落灯对不对」就没法核。半径固定像素，不随房间缩放。
    # data-* 是给界面弹参数用的：型号/光通量 IR 里没有，只带坐标与 z。
    o.append('<g class="gs-lum">')
    for i, rec in enumerate(lamp_meta):
        px, py = P(rec["x"], rec["y"])
        z = "" if rec["z"] is None else f' data-z="{rec["z"]:.2f}"'
        o.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.4" fill="#0f172a" '
                 f'stroke="#ffffff" stroke-width="1.1" data-i="{i}" '
                 f'data-x="{rec["x"]:.2f}" data-y="{rec["y"]:.2f}"{z}/>')
    o.append('</g>')

    tip = f"房间（蓝）· 灯位 {len(lamps)} 盏 · 家具 {len(furns)} 块 ／ 图纸线条 {n_line} 条"
    if n_out:
        tip += f"（另有 {n_out} 条在画布外，已裁）"
    if n_line == 0:
        tip += " —— 这张图纸在房间附近没有线条，只能核对房间与灯位"
    else:
        tip += " —— 重合即对"
    o.append(f'<text x="{PAD:.0f}" y="{PAD - 12:.0f}" font-size="13" fill="#0f172a">{tip}</text>')
    o.append("</svg>")

    Path(a.out).write_text("\n".join(o), encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(a.out), "lines": n_line, "lines_clipped": n_out,
                      "furniture": len(furns), "lamps": len(lamps),
                      "room_points": len(room_poly), "room_name": (room or {}).get("name")},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
