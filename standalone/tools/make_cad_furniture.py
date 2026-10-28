"""按轮廓生成两件「库里没有」的家具（#026 四联圆角桌 / #022 大桌）→ 3DS。

几何来源（全部从 布局图.dxf 读出，单位 cm → m）：
  #026：四角弧圆心 (24,67)(304,67)(24,347)(304,347)、r=85cm；外廓 280×280cm；
        横竖中线 x=164 / y=207 分成 4 块 140×140，**每块外角被 r=0.85m 弧挖掉（凹，不是倒圆）**
        → 4 张桌，整体中心 (1.64, 2.07)，外廓为四瓣花形
  #022：矩形 (390,465)-(920,695) cm = 5.30×2.30 m，中心 (6.55, 5.80)

输出（每个模型以自身 bbox 中心为原点，便于在 DIALux 里按「中心 + 旋转」落位）：
  cad_026_fourdesk.3ds   bbox 2.80×2.80
  cad_022_bigtable.3ds   bbox 5.30×2.30
假设（与 09-10 一致，均写在 manifest 里）：桌面高 0.75 m、厚 0.04 m、桌腿 5cm 方柱。
"""
from __future__ import annotations

import json
import math
import struct
from pathlib import Path

OUT = Path(__file__).resolve().parent
TOP_H, TOP_T = 0.75, 0.04          # 桌面高 / 板厚
LEG = 0.05                          # 桌腿截面
LEG_INSET = 0.07                    # 桌腿内缩
ARC_STEPS = 48


# ---------- 2D 轮廓 ----------
def scooped_square(cx, cy, size, r, corner):
    """size×size 方形（中心 cx,cy），把 `corner`（sw/se/ne/nw）那个角**挖掉**一个半径 r 的弧。

    依据：布局图.dxf 里四条弧的**弧心就在集群的四个角上**（24/304 × 67/347 cm），半径 85 cm
    ——弧心落在角上 → 角是被挖掉的（凹），不是倒圆（凸）。
    按 CCW 顺序遍历 sw→se→ne→nw；被挖的角用「入场切点→弧→出场切点」替掉直角点。
    """
    h = size / 2
    # corner: (入场切点, 出场切点, 弧起角, 弧止角)——弧心 = 该角自身
    spec = {
        "sw": ((cx - h, cy - h + r), (cx - h + r, cy - h), 90.0, 0.0),
        "se": ((cx + h - r, cy - h), (cx + h, cy - h + r), 180.0, 90.0),
        "ne": ((cx + h, cy + h - r), (cx + h - r, cy + h), 270.0, 180.0),
        "nw": ((cx - h + r, cy + h), (cx - h, cy + h - r), 360.0, 270.0),
    }
    corner_pt = {"sw": (cx - h, cy - h), "se": (cx + h, cy - h),
                 "ne": (cx + h, cy + h), "nw": (cx - h, cy + h)}
    path = []
    for c in ("sw", "se", "ne", "nw"):
        if c == corner:
            _, _, a0, a1 = spec[c]
            path += arc(corner_pt[c], r, a0, a1)   # 弧心 = 角本身
        else:
            path.append(corner_pt[c])
    return dedup(path)


def arc(center, r, a0, a1):
    return [(center[0] + r * math.cos(math.radians(a0 + (a1 - a0) * i / ARC_STEPS)),
             center[1] + r * math.sin(math.radians(a0 + (a1 - a0) * i / ARC_STEPS)))
            for i in range(ARC_STEPS + 1)]


def rect(cx, cy, w, h):
    return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2),
            (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


def dedup(pts, eps=1e-9):
    out = []
    for p in pts:
        if not out or abs(p[0] - out[-1][0]) > eps or abs(p[1] - out[-1][1]) > eps:
            out.append(p)
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) < eps and abs(out[0][1] - out[-1][1]) < eps:
        out.pop()
    return out


def norm_ccw(poly):
    """保证逆时针（正面积）。"""
    a = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        a += x1 * y2 - x2 * y1
    return poly if a > 0 else poly[::-1]


def centroid(poly):
    a = cx = cy = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        f = x1 * y2 - x2 * y1
        a += f
        cx += (x1 + x2) * f
        cy += (y1 + y2) * f
    a *= 0.5
    return (cx / (6 * a), cy / (6 * a))


def turn_sign(poly, idx):
    """CCW 多边形在顶点 idx 的转向符号：>0 凸，<0 凹。"""
    p0, p1, p2 = poly[idx - 1], poly[idx], poly[(idx + 1) % len(poly)]
    return (p1[0] - p0[0]) * (p2[1] - p1[1]) - (p1[1] - p0[1]) * (p2[0] - p1[0])


def nearest_idx(poly, pt):
    best, bd = 0, float("inf")
    for i, p in enumerate(poly):
        d = (p[0] - pt[0]) ** 2 + (p[1] - pt[1]) ** 2
        if d < bd:
            best, bd = i, d
    return best


def inside(poly, p):
    """射线法。"""
    x, y = p
    inside_flag = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y):
            xint = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < xint:
                inside_flag = not inside_flag
        j = i
    return inside_flag


# ---------- 3DS ----------
def chunk(kind, payload):
    return struct.pack("<HI", kind, len(payload) + 6) + payload


def zstring(t):
    return t.encode("ascii", "replace") + b"\x00"


def material(name, color):
    return chunk(0xAFFF, chunk(0xA000, zstring(name)) + chunk(0xA020, chunk(0x0011, bytes(color))))


def prism(poly, low, high):
    """多边形 → 柱体（顶/底用 shapely 三角化，**支持凹多边形**）。

    返回 (verts, faces, tri_area)：tri_area 是底面三角形面积和，用于断言三角化没跑出多边形。
    为什么不用扇形：从 0 号顶点扇形三角化只对凸多边形成立，凹的（如四瓣桌挖掉的角）
    会把凹进去的区域也填上——2026-10-10 实测：凹角在 DIALux 里被填成实体。
    """
    from shapely.geometry import Polygon as SPoly
    from shapely.ops import triangulate

    poly = norm_ccw(poly)
    n = len(poly)
    verts = [(x, y, z) for z in (low, high) for x, y in poly]
    idx = {(round(x, 9), round(y, 9)): i for i, (x, y) in enumerate(poly)}
    sp = SPoly(poly)

    def sarea(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    faces = []
    tri_area = 0.0
    for t in triangulate(sp):
        if not sp.covers(t.representative_point()):
            continue
        tri = list(t.exterior.coords)[:3]
        keys = [(round(x, 9), round(y, 9)) for x, y in tri]
        if any(k not in idx for k in keys):
            continue
        a, b, c = (idx[k] for k in keys)
        tri_area += abs(sarea(poly[a], poly[b], poly[c])) / 2
        # 底面 CCW、顶面 CW
        if sarea(poly[a], poly[b], poly[c]) < 0:
            b, c = c, b
        faces.append((a, b, c))
        faces.append((a + n, c + n, b + n))
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, j + n))
        faces.append((i, j + n, i + n))
    return verts, faces, tri_area


def mesh(name, vertices, faces, mat):
    verts = chunk(0x4110, struct.pack("<H", len(vertices))
                  + b"".join(struct.pack("<fff", *v) for v in vertices))
    group = chunk(0x4130, zstring(mat) + struct.pack("<H", len(faces))
                  + b"".join(struct.pack("<H", i) for i in range(len(faces))))
    polys = chunk(0x4120, struct.pack("<H", len(faces))
                  + b"".join(struct.pack("<HHHH", *f, 7) for f in faces) + group)
    return chunk(0x4000, zstring(name) + chunk(0x4100, verts + polys))


def build(name, outlines, legs_spec):
    """outlines: [(poly, )...]；legs_spec: 每个多边形的腿候选点"""
    objects, manifest = [], []
    for k, (poly, leg_pts) in enumerate(zip(outlines, legs_spec)):
        poly = dedup(poly)
        goal = abs(_area(poly))
        v, f, tri = prism(poly, TOP_H - TOP_T, TOP_H)
        assert abs(tri - goal) < 1e-6 * max(1.0, goal), \
            f"三角化面积 {tri:.4f} ≠ 多边形面积 {goal:.4f}（三角化跑出轮廓了）"
        objects.append(mesh(f"{name}_S{k+1}_top", v, f, "wood"))
        kept = 0
        for lx, ly in leg_pts:
            legpoly = rect(lx, ly, LEG, LEG)
            if all(inside(poly, p) for p in legpoly):
                vv, ff, _ = prism(legpoly, 0.0, TOP_H - TOP_T)
                objects.append(mesh(f"{name}_S{k+1}_leg{kept}", vv, ff, "steel"))
                kept += 1
        if kept == 0:
            vv, ff, _ = prism(poly, 0.0, TOP_H - TOP_T)
            objects.append(mesh(f"{name}_S{k+1}_slab", vv, ff, "steel"))
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        manifest.append({"solid": k + 1, "area_m2": round(abs(_area(poly)), 4),
                         "bbox_m": [round(max(xs) - min(xs), 4), round(max(ys) - min(ys), 4)],
                         "legs": kept, "top_height_m": TOP_H, "height_status": "trial assumption"})
    editor = chunk(0x3D3D, chunk(0x3D3E, struct.pack("<I", 3))
                   + chunk(0x0100, struct.pack("<f", 1.0))
                   + material("wood", (174, 142, 103))
                   + material("steel", (94, 99, 104)) + b"".join(objects))
    (OUT / f"{name}.3ds").write_bytes(chunk(0x4D4D, chunk(0x0002, struct.pack("<I", 3)) + editor))
    return manifest


def _area(poly):
    a = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        a += x1 * y2 - x2 * y1
    return a / 2


def center_at_origin(polys):
    """把一组多边形整体平移到 bbox 中心为原点。"""
    xs = [p[0] for poly in polys for p in poly]
    ys = [p[1] for poly in polys for p in poly]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    return [[(x - cx, y - cy) for x, y in poly] for poly in polys], (cx, cy)


def main() -> int:
    manifest = {"assumptions": {"top_height_m": TOP_H, "top_thickness_m": TOP_T,
                                "leg_section_m": LEG, "leg_inset_m": LEG_INSET,
                                "note": "几何来自 布局图.dxf 实读；高度为试作假设"}}

    # ---- #026 四联圆角桌：4 张 1.4×1.4，各一个外圆角 r=0.85，整体中心 (1.64, 2.07) ----
    cxs, cys, S, R = 1.64, 2.07, 1.40, 0.85
    # 每个象限的「外角」= 离集群中心最远的那个角（与 DXF 四条弧同心）
    quad = [(-0.7, -0.7, "sw"), (0.7, -0.7, "se"), (-0.7, 0.7, "nw"), (0.7, 0.7, "ne")]
    polys_026 = [scooped_square(cxs + dx, cys + dy, S, R, c) for dx, dy, c in quad]
    legs_026 = []
    for poly, (dx, dy, c) in zip(polys_026, quad):
        h = S / 2 - LEG_INSET
        legs_026.append([(cxs + dx + sx * h, cys + dy + sy * h) for sx in (-1, 1) for sy in (-1, 1)])
    # —— 断言（能分辨凹凸）：面积 = 方形 − 四分之一圆盘；且弧顶处转向必须为负（凹） ——
    # 图上两边都停在切点、弧心在角上 → 挖掉的是整个 πr²/4（不是倒圆角的 r²−πr²/4）
    expect = S * S - math.pi * R * R / 4
    hh = S / 2
    mid_deg = {"sw": 45.0, "se": 135.0, "ne": 225.0, "nw": 315.0}
    for poly, (dx, dy, c) in zip(polys_026, quad):
        dcx, dcy = cxs + dx, cys + dy
        corner = {"sw": (dcx - hh, dcy - hh), "se": (dcx + hh, dcy - hh),
                  "ne": (dcx + hh, dcy + hh), "nw": (dcx - hh, dcy + hh)}[c]
        a = abs(_area(poly))
        assert abs(a - expect) < 5e-3, f"面积不符 {c}: {a} vs {expect}"
        m = math.radians(mid_deg[c])
        apex = (corner[0] + R * math.cos(m), corner[1] + R * math.sin(m))
        i = nearest_idx(poly, apex)
        assert turn_sign(poly, i) < 0, f"{c} 的弧不是凹的（转向 ≥ 0）→ 方向又搞反了"
    print(f"[自检] #026 四块面积 ≈ {expect:.4f} m²（=1.96 − πr²/4），且弧顶处转向为负（凹）→ 四角确为被挖掉")
          
    polys_026_c, off026 = center_at_origin(polys_026)
    legs_026_c = [[(x - off026[0], y - off026[1]) for x, y in pts] for pts in legs_026]

    # —— 旧断言（已废弃：对凹/凸两种方向都成立，拦不住方向错误）——
    manifest["026"] = {"source": "布局图.dxf 四角弧(圆心 24/304 × 67/347cm, r=85cm) + 中线 x=164/y=207",
                       "world_center_m": [cxs, cys], "bbox_m": [2.8, 2.8], "desks": 4,
                       "solids": build("cad_026_fourdesk", polys_026_c, legs_026_c)}

    # ---- #022 大桌：单块 5.30×2.30，中心 (6.55, 5.80) ----
    cxb, cyb, W, Hh = 6.55, 5.80, 5.30, 2.30
    poly_022 = [rect(cxb, cyb, W, Hh)]
    hx, hy = W / 2 - LEG_INSET, Hh / 2 - LEG_INSET
    legs_022 = [[(cxb + sx * hx, cyb + sy * hy) for sx in (-1, 1) for sy in (-1, 1)]]
    poly_022_c, off022 = center_at_origin(poly_022)
    legs_022_c = [[(x - off022[0], y - off022[1]) for x, y in pts] for pts in legs_022]
    manifest["022"] = {"source": "布局图.dxf 矩形 (390,465)-(920,695) cm",
                       "world_center_m": [cxb, cyb], "bbox_m": [W, Hh], "desks": 1,
                       "solids": build("cad_022_bigtable", poly_022_c, legs_022_c)}

    (OUT / "cad_furniture_manifest_20261010.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- 预览 SVG（世界坐标，叠 DXF 原轮廓）----
    allp = polys_026 + poly_022
    xs = [p[0] for poly in allp for p in poly]
    ys = [p[1] for poly in allp for p in poly]
    sc, mg = 110.0, 40.0
    w, h = (max(xs) - min(xs)), (max(ys) - min(ys))
    Wp, Hp = w * sc + 2 * mg, h * sc + 2 * mg + 30

    def P(x, y):
        return (mg + (x - min(xs)) * sc, mg + 20 + (max(ys) - y) * sc)

    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wp:.0f}" height="{Hp:.0f}" '
         f'viewBox="0 0 {Wp:.0f} {Hp:.0f}" font-family="Segoe UI, Microsoft YaHei, sans-serif">',
         '<rect width="100%" height="100%" fill="#fff"/>']
    for poly, col in [(p, "#1e40af") for p in polys_026] + [(p, "#15803d") for p in poly_022]:
        pts = " ".join(f"{P(x, y)[0]:.1f},{P(x, y)[1]:.1f}" for x, y in poly)
        o.append(f'<polygon points="{pts}" fill="#dbeafe" stroke="{col}" stroke-width="1.4"/>')
    o.append(f'<text x="{mg:.0f}" y="14" font-size="13">生成的轮廓：#026 四联圆角桌（蓝，2.8×2.8，4 块各 r=0.85 外圆角）'
             f' ／ #022 大桌（绿，5.30×2.30）</text>')
    o.append("</svg>")
    (OUT / "cad_furniture_preview.svg").write_text("\n".join(o), encoding="utf-8")
    (OUT / "cad_furniture_preview.html").write_text(
        '<!DOCTYPE html>\n<html lang="zh"><head><meta charset="utf-8">'
        '<style>html,body{margin:0;background:#fff}svg{width:100%;height:auto;display:block}</style>'
        '</head><body>\n' + "\n".join(o) + '\n</body></html>', encoding="utf-8")

    print("生成完成：")
    print(f"  cad_026_fourdesk.3ds  solids={len(manifest['026']['solids'])}  bbox 2.8×2.8  中心({cxs},{cys})")
    for s in manifest["026"]["solids"]:
        print(f"     solid{s['solid']}: {s['bbox_m']} 面积{s['area_m2']} 腿{s['legs']}")
    print(f"  cad_022_bigtable.3ds  solids={len(manifest['022']['solids'])}  bbox 5.3×2.3  中心({cxb},{cyb})")
    for s in manifest["022"]["solids"]:
        print(f"     solid{s['solid']}: {s['bbox_m']} 面积{s['area_m2']} 腿{s['legs']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
