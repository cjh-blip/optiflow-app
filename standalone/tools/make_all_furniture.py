"""把范围内每一件家具都「按图纸轮廓」捏成独立 .3ds（cjh 2026-10-10 定：全部手捏）。

范围：只做桌子 + 白板（排除 #021 —— 它是顶墙那排柜/架之一，不是桌子）。
每件：取 IR 里该空间的 footprint 多边形（它在世界坐标里就带着朝向）→
      平移使 bbox 中心到原点 → 出 .3ds；落位时 **位置 = bbox 中心、旋转恒为 0**。
特例：
  #026 四瓣桌 —— IR 只有四分之一，按 DXF 四角弧重建 4 张带凹角的桌；
  #039 白板 —— 按 0.07×1.88 薄条轮廓捏成竖板（高 1.8 m 试作），薄面天然朝房间。

用法：python make_all_furniture.py <step1_v2.json> <out_dir>
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_cad_furniture import (  # noqa: E402
    TOP_H, TOP_T, LEG, LEG_INSET, chunk, zstring, material, prism, mesh,
    dedup, rect, inside, scooped_square, _area,
)

BOARD_H = 1.80          # 白板高（试作假设；图纸是平面图无高度）
# 范围：只做桌子 + 白板（cjh 2026-10-10）。跳过：
#   #021 —— 它是顶墙那排柜/架之一，不是桌子
#   #001/002/003/006/012/014/016/018 —— 柜/架/靠墙件，本轮不做
SKIP = {"021", "001", "002", "003", "006", "012", "014", "016", "018"}
NOTE = {
    "021": "顶墙那排柜/架之一，不是桌子 → 不做",
    "026": "四瓣桌：IR 只抓到四分之一，按 DXF 四角弧（圆心在四角、r=0.85）重建 4 张",
    "039": "白板：按图纸 0.07×1.88 薄条轮廓捏成竖板，高度 1.8 m 试作；薄面朝房间",
    "022": "大桌：库内无对应件，按图纸 5.30×2.30 轮廓捏",
    "027": "长桌：库件 桌子P4+P1 形状怪（长条+半环+环），改按图纸 3.56×1.50 矩形轮廓捏",
}


def short(sid: str) -> str:
    for p in sid.split("_"):
        if p.isdigit():
            return p
    return sid[:8]


def bbox_center(polys):
    xs = [p[0] for poly in polys for p in poly]
    ys = [p[1] for poly in polys for p in poly]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def shift(polys, cx, cy):
    return [[(x - cx, y - cy) for x, y in poly] for poly in polys]


def legs_for(poly, inset=LEG_INSET):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    x0, x1 = min(xs) + inset, max(xs) - inset
    y0, y1 = min(ys) + inset, max(ys) - inset
    return [(x, y) for x in (x0, x1) for y in (y0, y1)]


def build_item(name, polys, leg_pts, z_low, z_high):
    objects, solids = [], []
    for k, poly in enumerate(polys):
        poly = dedup(poly)
        goal = abs(_area(poly))
        if z_low is None:
            # 整块从地面到 z_high（白板：立地竖板）——不再只建顶板
            v, f, tri = prism(poly, 0.0, z_high)
            assert abs(tri - goal) < 5e-3 * max(1.0, goal), f"{name} 三角化面积异常"
            objects.append(mesh(f"{name}_S{k+1}_panel", v, f, "wood"))
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            solids.append({"solid": k + 1, "bbox_m": [round(max(xs) - min(xs), 4), round(max(ys) - min(ys), 4)],
                           "area_m2": round(goal, 4), "legs": 0, "height_m": z_high})
            continue
        v, f, tri = prism(poly, z_high - TOP_T, z_high)
        assert abs(tri - goal) < 5e-3 * max(1.0, goal), f"{name} 三角化面积 {tri:.4f} ≠ {goal:.4f}"
        objects.append(mesh(f"{name}_S{k+1}_top", v, f, "wood"))
        kept = 0
        for lx, ly in (leg_pts[k] if k < len(leg_pts) else []):
            lp = rect(lx, ly, LEG, LEG)
            if all(inside(poly, p) for p in lp):
                vv, ff, _ = prism(lp, z_low, z_high - TOP_T)
                objects.append(mesh(f"{name}_S{k+1}_leg{kept}", vv, ff, "steel"))
                kept += 1
        if kept == 0:
            vv, ff, _ = prism(poly, z_low, z_high - TOP_T)
            objects.append(mesh(f"{name}_S{k+1}_pedestal", vv, ff, "steel"))
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        solids.append({"solid": k + 1, "bbox_m": [round(max(xs) - min(xs), 4), round(max(ys) - min(ys), 4)],
                       "area_m2": round(goal, 4), "legs": kept, "height_m": z_high})
    editor = chunk(0x3D3D, chunk(0x3D3E, struct_pack(3))
                   + chunk(0x0100, struct_pack(1.0, float_=True))
                   + material("wood", (174, 142, 103))
                   + material("steel", (94, 99, 104)) + b"".join(objects))
    return chunk(0x4D4D, chunk(0x0002, struct_pack(3)) + editor), solids


def struct_pack(n, float_=False):
    import struct
    return struct.pack("<f", n) if float_ else struct.pack("<I", n)


def main() -> int:
    ir_path, out_dir = sys.argv[1], Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    d = json.load(open(ir_path, encoding="utf-8"))
    spaces = [s for s in d["storeys"][0]["spaces"] if str(s.get("name", "")).startswith("家具_")]

    manifest = {"source": str(ir_path), "note": "全部按图纸轮廓手捏；落位=位置(bbox中心)+旋转0", "items": []}
    n = 0
    for sp in spaces:
        k = short(sp["id"])
        if k in SKIP:
            print(f"  #{k} 跳过：{NOTE.get(k,'')}")
            continue
        poly = [p[:2] for p in sp["polygon"]]

        if k == "026":     # 四瓣桌：重建 4 张带凹角
            S, R = 1.40, 0.85
            quad = [(-0.7, -0.7, "sw"), (0.7, -0.7, "se"), (-0.7, 0.7, "nw"), (0.7, 0.7, "ne")]
            polys = [scooped_square(1.64 + dx, 2.07 + dy, S, R, c) for dx, dy, c in quad]
            z_low, z_high = 0.0, TOP_H
            legs = [legs_for(p) for p in polys]
        elif k == "039":   # 白板：竖板
            polys = [poly]
            z_low, z_high = None, BOARD_H      # 整块从地面起（立地）
            legs = [[]]
        else:              # 普通桌
            polys = [poly]
            z_low, z_high = 0.0, TOP_H
            legs = [legs_for(poly)]

        cx, cy = bbox_center(polys)
        polys_c = shift(polys, cx, cy)
        legs_c = [[(x - cx, y - cy) for x, y in pts] for pts in legs]

        name = f"T{k}"
        data, solids = build_item(name, polys_c, legs_c, z_low, z_high)
        (out_dir / f"{name}.3ds").write_bytes(data)
        mn = {"ir_space": k, "model": f"{name}.3ds", "world_center": [round(cx, 4), round(cy, 4)],
              "rot": 0, "z_bottom_m": 0.0, "solids": solids, "note": NOTE.get(k, "")}
        manifest["items"].append(mn)
        n += 1
        print(f"  #{k} → {name}.3ds  中心=({cx:.3f},{cy:.3f})  实体 {len(solids)}  "
              f"面积 {sum(s['area_m2'] for s in solids):.3f} m²")

    (out_dir / "cad_items_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n共 {n} 件 → {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
