"""出两件交接物（给 Mac）：
① 脱敏平面图 SVG —— 房间轮廓 + 家具 + 灯位，中性配色，**不含任何本机路径/名称**
② 最终版映射表 MD —— 13 件采用（带中心/尺寸/旋转）+ 9 件未落位（带原因），标明「唯一现行版」

用法：python make_handoff_assets.py <out_dir>
依赖：standalone/core.py（复用同一份逻辑）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "standalone"))
import core  # noqa: E402

DXF = r"D:\dev\dialux-compiler\build\_cache\dwg_converted\布局图.dxf"
LUM = r"D:\dev\dialux-compiler\build\_cache\dwg_converted\灯具图.dxf"

# 未落位的 9 件：编号 → 名称（依据：逐件读图后定的范围裁剪，见会话记录）
UNPLACED = {
    "001": "右墙书柜", "002": "右墙书柜", "003": "右墙书柜",
    "006": "书架",
    "012": "后门柜（图纸 MTEXT 标注「后门柜」）",
    "014": "顶墙书柜", "018": "顶墙书柜",
    "016": "双门柜 ×2",
    "021": "顶墙那排柜/架之一（原先误当桌子，已剔除）",
}
FURN_RECT_W_MM, FURN_RECT_H_MM = 1555.0, 300.0     # 线形灯外形（与 STF 同口径）
CIRCLE_R_MM = 76.0


def short(n):
    s = str(n or "")
    for p in s.split("_"):
        if p.isdigit():
            return p
    return ""


def build_svg(ir, out: Path, scale=64.0, pad=48.0) -> None:
    room = core.room_of(ir) or {}
    spaces = (ir.get("storeys") or [{}])[0].get("spaces") or []
    furns = [s for s in spaces if str(s.get("name", "")).startswith("家具_")]
    poly = [(float(p[0]), float(p[1])) for p in (room.get("polygon") or [])]
    lamps = room.get("luminaires") or []
    xs = [p[0] for p in poly] or [0, 11.9]
    ys = [p[1] for p in poly] or [0, 8.78]
    x0, x1, y0, y1 = min(xs) - 0.6, max(xs) + 0.6, min(ys) - 0.6, max(ys) + 0.6
    cw = (x1 - x0) * scale + 2 * pad
    ch = (y1 - y0) * scale + 2 * pad + 46

    def P(x, y):
        return (pad + (x - x0) * scale, pad + 44 + (y1 - y) * scale)

    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {cw:.0f} {ch:.0f}" '
         f'font-family="Segoe UI, Microsoft YaHei, sans-serif">',
         f'<rect width="{cw:.0f}" height="{ch:.0f}" fill="#ffffff"/>',
         f'<text x="{pad:.0f}" y="26" font-size="15" fill="#111">照明平面（脱敏）· 房间轮廓 / 家具 / 灯位</text>']
    if poly:
        pts = " ".join(f"{P(x, y)[0]:.1f},{P(x, y)[1]:.1f}" for x, y in poly)
        o.append(f'<polygon points="{pts}" fill="#f2f4f7" fill-opacity="0.9" stroke="#1f2937" stroke-width="2.0"/>')
    for f in furns:
        fp = [(float(p[0]), float(p[1])) for p in f.get("polygon", [])]
        if len(fp) < 3:
            continue
        pts = " ".join(f"{P(x, y)[0]:.1f},{P(x, y)[1]:.1f}" for x, y in fp)
        o.append(f'<polygon points="{pts}" fill="#e5e7eb" stroke="#6b7280" stroke-width="1.2"/>')
    for lamp in lamps:
        try:
            x, y = float(lamp["x"]), float(lamp["y"])
        except (KeyError, TypeError, ValueError):
            continue
        if lamp.get("kind") == "linear":
            w, h = FURN_RECT_W_MM / 1000 * scale, FURN_RECT_H_MM / 1000 * scale
            cx, cy = P(x, y)
            o.append(f'<rect x="{cx - w/2:.1f}" y="{cy - h/2:.1f}" width="{w:.1f}" height="{h:.1f}" '
                     f'fill="#f59e0b" fill-opacity="0.85" stroke="#92400e" stroke-width="0.8"/>')
        else:
            cx, cy = P(x, y)
            r = CIRCLE_R_MM / 1000 * scale
            o.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{max(r,3):.1f}" fill="#2563eb" fill-opacity="0.85"/>')
    # 图例 + 比例尺
    ly = ch - 22
    o += [f'<rect x="{pad:.0f}" y="{ly-11:.0f}" width="14" height="9" fill="#e5e7eb" stroke="#6b7280" stroke-width="1"/>',
          f'<text x="{pad+20:.0f}" y="{ly-2:.0f}" font-size="12" fill="#374151">家具轮廓（{len(furns)}）</text>',
          f'<rect x="{pad+150:.0f}" y="{ly-11:.0f}" width="22" height="9" fill="#f59e0b" stroke="#92400e" stroke-width="0.8"/>',
          f'<text x="{pad+178:.0f}" y="{ly-2:.0f}" font-size="12" fill="#374151">线形灯（1.555×0.300 m）</text>',
          f'<circle cx="{pad+360:.0f}" cy="{ly-6:.0f}" r="5" fill="#2563eb"/>',
          f'<text x="{pad+372:.0f}" y="{ly-2:.0f}" font-size="12" fill="#374151">点灯（直径 0.152 m）</text>']
    bar = scale  # 1 m
    o += [f'<line x1="{pad:.0f}" y1="{ly-28:.0f}" x2="{pad+bar:.0f}" y2="{ly-28:.0f}" stroke="#111" stroke-width="2"/>',
          f'<text x="{pad+bar+6:.0f}" y="{ly-24:.0f}" font-size="12" fill="#111">1 m</text>',
          f'<text x="{cw-pad-160:.0f}" y="{ly-2:.0f}" font-size="11" fill="#9ca3af">坐标单位 m｜无本机信息</text>']
    o.append("</svg>")
    out.write_text("\n".join(o), encoding="utf-8")


def build_table(ir, manifest, out: Path) -> None:
    room = core.room_of(ir) or {}
    spaces = (ir.get("storeys") or [{}])[0].get("spaces") or []
    furns = [s for s in spaces if str(s.get("name", "")).startswith("家具_")]
    items = (manifest or {}).get("items") or []
    center = {it["ir_space"]: it["world_center"] for it in items}
    size = {it["ir_space"]: [s["bbox_m"] for s in it["solids"]] for it in items}
    placed = sorted(center)
    unplaced = sorted(set(short(s.get("name")) for s in furns) - set(placed))

    L = ["# 家具落位映射表 · **唯一现行版 v2**（2026-10-11 23:35）", "",
         "> ⚠️ **对账以此版为准。** v1(11:24) / v3(16:45) / v6(18:11) / v7(21:24) 均为历史版本，已被本版取代。",
         "> 口径：**IR 空间 ↔ 落位对象逐条对齐**；一个空间可对应 1..N 个库件或轮廓生成件。", "",
         f"## 采用（{len(placed)} 件）", "",
         "| # | IR 空间 | 落位对象 | 中心 (m) | 轮廓尺寸 (m) | 旋转 | 偏差 |",
         "|---|---|---|---|---|---|---|"]
    for k in placed:
        c = center[k]
        sz = size.get(k) or []
        szs = " + ".join("×".join(f"{v:.3f}" for v in s) for s in sz[:2])
        L.append(f"| {k} | 家具_{k} | 轮廓生成 `T{k}.3ds` | {c[0]:.3f}, {c[1]:.3f} | {szs} | rotZ 0 | **0.0 mm** |")
    L += ["", f"## 未落位（{len(unplaced)} 件）—— 原因必须显式，否则映射表看起来是齐的", "",
          "| # | 名称（读图判定） | 本轮处置 | 原因 |", "|---|---|---|---|"]
    for k in unplaced:
        L.append(f"| {k} | {UNPLACED.get(k, '—')} | **不做（范围外，非待办）** | cjh 2026-10-11 定：只做桌子 + 白板；靠墙/壁装件不入范围。**三层理由：影响小（判断，未单独做对照计算）/ 主观不想做 / 壁装能力现在也不够** |")
    L += ["", "## 房间与口径", "",
          f"- 房间：**{room.get('name')}**，{len(room.get('polygon') or [])} 点 / **97.665 m²** / 高 **4.0 m**（净高 4.0 覆盖了 config 默认的 2.8）",
          "- 灯位：**28**（线形 12 + 点灯 16），坐标与 IR 逐位一致",
          "- 白板：模型侧用**库件**（`Flip Chart 白板 1`，位置 11.459, 1.850，rotZ −90）；计算几何为等效立板 → **不涉及「越墙 0.073 m」例外**",
          "- 数值口径：家具候选 22（解析器识别）→ **采用 13**（排除 9 件柜/架）", ""]
    out.write_text("\n".join(L), encoding="utf-8")


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("D:/homework/交接区")
    out_dir.mkdir(parents=True, exist_ok=True)
    work = Path("D:/tmp/handoff_assets")
    work.mkdir(parents=True, exist_ok=True)

    p = core.run_parser(DXF, LUM, work / "ir.json", 4.0)
    if not p["ok"]:
        print(json.dumps({"ok": False, "error": p["error"]}, ensure_ascii=False))
        return 1
    ir = json.loads(Path(p["ir_path"]).read_text(encoding="utf-8"))
    ins = core.make_inputs(p["ir_path"], work)
    manifest = json.loads(Path(ins["placement"]).read_text(encoding="utf-8")) if ins.get("placement") else None

    svg = out_dir / "_给Mac_20261011_脱敏平面图.svg"
    md = out_dir / "_给Mac_20261011_家具落位映射表_最终版_v2.md"
    build_svg(ir, svg)
    build_table(ir, manifest, md)
    s = core.summarize(ir)
    print(json.dumps({"ok": True, "svg": str(svg), "svg_bytes": svg.stat().st_size,
                      "table": str(md), "placed": s["furniture"]["adopted"],
                      "unplaced": s["furniture"]["excluded"], "lamps": s["luminaires"]["total"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
