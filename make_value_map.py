"""给 Mac 的两件：① 渲染/伪彩图原图（带出处标注） ② 「数值 → 页码行」对照表。"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import fitz  # PyMuPDF

EV = Path(r"D:\homework\optic_learning\04_Projects\lighting_design\03_同源链打通\evidence_step3b")
OUT = Path(r"D:\homework\交接区")
PDF = Path(r"D:\dev\dialux-compiler\build\reports\208_v33_report.pdf")

# ① 图片：同一次计算 = 2026-10-11 04:31–04:33（计算）/ 04:39–05:06（存盘与出报告）
IMAGES = [
    ("w31_calc90s.png",   "计算进行中/完成时的界面（t+90s）",      "same-run", "2026-10-11 04:33:10"),
    ("w31_ugrpage.png",   "工作面页（带品红数值网格）",              "same-run", "2026-10-11 04:35:39"),
    ("w31_summary.png",   "结果摘要页（含分布图）",                  "same-run", "2026-10-11 04:37:30"),
    ("w33_rendered.png",  "出报告时的渲染页",                        "same-run", "2026-10-11 04:56:45"),
    ("w26_render.png",    "3D 渲染（28 灯 + 新家具外形）",           "same-model-earlier-calc", "2026-10-11 03:32:16"),
    ("w24_render.png",    "3D 渲染（同上，更早一轮）",               "same-model-earlier-calc", "2026-10-11 03:03:14"),
    ("calculation_result_3d.png", "09-10 那轮的渲染（另一次运行）",  "different-run", "2026-09-10 16:53:23"),
]
SRC_EXTRA = {"calculation_result_3d.png": Path(r"D:\dev\dialux-reconstruction-20260910")}

VALUES = [
    ("维持平均照度 Ē", r"825\s*lx", "825 lx"),
    ("最小照度 E最小", r"328\s*lx", "328 lx"),
    ("最大照度 E最大", r"1053\s*lx", "1053 lx"),
    ("均匀度 U₀ (g1)", r"0\.40\s*\n?\s*\(≥\s*0\.60\)", "0.40 (≥ 0.60)"),
    ("g2", r"0\.31\s*\n?\s*WP1", "0.31 → WP1"),
    ("功率密度 LPD", r"13\.53\s*W/m²", "13.53 W/m²"),
    ("LPD/100lx", r"1\.64\s*W/m²/100", "1.64 W/m²/100 lx"),
    ("能耗估算", r"3271\s*kWh/a", "3271 kWh/a"),
    ("能耗上限", r"3450\s*kWh/a", "3450 kWh/a"),
    ("工作面高度", r"0\.750\s*m", "0.750 m"),
    ("房间外包", r"11\.900\s*m\s*x\s*8\.780", "11.900 × 8.780 m"),
    ("灯具件数（NVC）", r"\b16\s*\n?\s*NVC", "16 → NVC 行"),
    ("灯具件数（OPPLE）", r"\b12\s*\n?\s*Opple", "12 → Opple 行（16+12=28）"),
    ("OPPLE 光通", r"3500\s*lm\s*\n?\s*116\.7", "3500 lm / 116.7 lm/W"),
    ("NVC 光通", r"6429\s*lm\s*\n?\s*107\.0", "6429 lm / 107.0 lm/W"),
    ("色温", r"色温\s*\n?\s*3000\s*K", "色温 3000 K"),
    ("CRI", r"CRI\s*\n?\s*100", "CRI 100"),
    ("目标照度", r"≥\s*500\s*lx", "≥ 500 lx"),
    ("目标均匀度", r"≥\s*0\.60", "≥ 0.60"),
]


def main() -> int:
    img_dir = OUT / "_给Mac_20261012_同源渲染图"
    img_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, desc, tag, when in IMAGES:
        src = (SRC_EXTRA.get(name, EV)) / name
        if not src.exists():
            rows.append((name, desc, tag, when, "缺 ✗"))
            continue
        shutil.copy2(src, img_dir / name)
        rows.append((name, desc, tag, when, f"{src.stat().st_size/1024:.0f} KB"))

    doc = fitz.open(str(PDF))
    page_lines = []
    for label, pat, shown in VALUES:
        rx = re.compile(pat)
        hits = []
        for i, page in enumerate(doc, start=1):
            txt = page.get_text()
            m = rx.search(txt)
            if m:
                line = next((ln.strip() for ln in txt.splitlines() if ln.strip()), "")
                line = " ".join(txt[m.start():m.start() + 60].split())
                hits.append((i, line))
            if len(hits) >= 3:
                break
        page_lines.append((label, shown, hits))
    total = doc.page_count
    doc.close()

    md = ["# 数值 → 报告页码行 对照表（同源报表 31 页）", "",
          f"> 来源：`_给Mac_20261011_同源报表31页.pdf`（{total} 页）。每条给**首次命中页 + 该行原文**（多条命中另注）。",
          "> 用途：验收里「随机抽 5 个数字、5/5 能追到报告页」的凭据。", "",
          "| 数值 | 值 | 页码 | 该行原文（截断） |", "|---|---|---|---|"]
    for label, val, hits in page_lines:
        if hits:
            p, line = hits[0]
            extra = f"（另在 {', '.join(f'p{x}' for x, _ in hits[1:])} 重复）" if len(hits) > 1 else ""
            md.append(f"| {label} | `{val}` | **p{p}**{extra} | {line} |")
        else:
            md.append(f"| {label} | `{val}` | **未命中** ✗ | — |")
    md += ["", "## 渲染图清单（出处标注）", "",
           "| 文件 | 内容 | 同源性 | 时间 |", "|---|---|---|---|"]
    for name, desc, tag, when, size in rows:
        t = {"same-run": "**同一次计算** ✓", "same-model-earlier-calc": "同一工程、**早一轮计算** ✗",
             "different-run": "**另一次运行** ✗"}.get(tag, tag)
        md.append(f"| `{name}`（{size}） | {desc} | {t} | {when} |")

    (OUT / "_给Mac_20261012_数值与页码行对照表.md").write_text("\n".join(md), encoding="utf-8")
    print(json.dumps({"ok": True, "images": len(rows), "img_dir": str(img_dir),
                      "map": "_给Mac_20261012_数值与页码行对照表.md",
                      "hit": sum(1 for _, _, h in page_lines if h), "total": len(page_lines)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
