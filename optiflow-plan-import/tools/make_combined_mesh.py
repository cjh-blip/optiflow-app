"""把 13 件家具生成「一个合并的 .3ds」，坐标相对某个基点（默认基地里那件组合家具的原点 (0, 4.36, 0)）。

用途：替换 09-10 基地里组合家具的几何文件
  Project/Furniture/80_0/FE-90-E3-A5-05-49-4F-26-86-2A-14-53-DB-E4-E6-BF.3ds
对象本身不动 → 它照旧显示、照旧参与计算，外形换成我们的 13 件。

用法：python make_combined_mesh.py <step1_v2.json> <out.3ds> [base_x base_y]
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_cad_furniture import (  # noqa: E402
    TOP_H, TOP_T, LEG, LEG_INSET, chunk, zstring, material, prism, mesh,
    dedup, rect, inside, scooped_square,
)

BOARD_H = 1.80
SKIP = {"021", "001", "002", "003", "006", "012", "014", "016", "018"}   # 柜/架不做
BASE = (0.0, 4.36)          # 基地里组合家具的原点，几何要相对它表达


def short(sid: str) -> str:
    for p in sid.split("_"):
        if p.isdigit():
            return p
    return sid[:8]


def main() -> int:
    ir_path, out_path = Path(sys.argv[1]), Path(sys.argv[2])
    bx, by = (float(sys.argv[3]), float(sys.argv[4])) if len(sys.argv) > 4 else BASE

    d = json.loads(ir_path.read_text(encoding="utf-8"))
    spaces = [s for s in d["storeys"][0]["spaces"] if str(s.get("name", "")).startswith("家具_")]

    objects, solids, n_legs = [], [], 0
    for sp in spaces:
        k = short(sp["id"])
        if k in SKIP:
            continue
        poly = [(x - bx, y - by) for x, y in (p[:2] for p in sp["polygon"])]

        if k == "026":      # 四瓣桌：四张带凹角的桌
            polys = [scooped_square(1.64 + dx - bx, 2.07 + dy - by, 1.40, 0.85, c)
                     for dx, dy, c in [(-0.7, -0.7, "sw"), (0.7, -0.7, "se"),
                                       (-0.7, 0.7, "nw"), (0.7, 0.7, "ne")]]
            z_low, z_high = 0.0, TOP_H
        elif k == "039":    # 白板：整块竖板
            polys = [poly]
            z_low, z_high = None, BOARD_H
        else:
            polys = [poly]
            z_low, z_high = 0.0, TOP_H

        for j, p in enumerate(polys):
            p = dedup(p)
            if z_low is None:
                v, f, _ = prism(p, 0.0, z_high)
                objects.append(mesh(f"T{k}_S{j}_panel", v, f, "wood"))
                continue
            v, f, _ = prism(p, z_high - TOP_T, z_high)
            objects.append(mesh(f"T{k}_S{j}_top", v, f, "wood"))
            xs = [q[0] for q in p]
            ys = [q[1] for q in p]
            kept = 0
            for lx in (min(xs) + LEG_INSET, max(xs) - LEG_INSET):
                for ly in (min(ys) + LEG_INSET, max(ys) - LEG_INSET):
                    lp = rect(lx, ly, LEG, LEG)
                    if all(inside(p, q) for q in lp):
                        vv, ff, _ = prism(lp, z_low, z_high - TOP_T)
                        objects.append(mesh(f"T{k}_S{j}_leg{kept}", vv, ff, "steel"))
                        kept += 1
            if kept == 0:
                vv, ff, _ = prism(p, z_low, z_high - TOP_T)
                objects.append(mesh(f"T{k}_S{j}_pedestal", vv, ff, "steel"))
            n_legs += kept
        solids.append(k)

    editor = chunk(0x3D3D, chunk(0x3D3E, struct.pack("<I", 3))
                   + chunk(0x0100, struct.pack("<f", 1.0))
                   + material("wood", (174, 142, 103))
                   + material("steel", (94, 99, 104)) + b"".join(objects))
    data = chunk(0x4D4D, chunk(0x0002, struct.pack("<I", 3)) + editor)
    out_path.write_bytes(data)
    print(f"合并网格：{len(solids)} 件家具 → {out_path.name}（{len(data)/1024:.1f} KB）")
    print(f"  套数 {len(solids)}；网格对象 {len(objects)} 个（桌腿 {n_legs} 条）")
    print(f"  基点 = ({bx}, {by})；件号：{', '.join(solids)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
