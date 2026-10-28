# -*- coding: utf-8 -*-
"""重建测试用最小 DIALux 报表 PDF（tests/fixtures/sample_report.pdf）。

为什么手造：真机报表动辄几十 MB，且含项目与厂家信息，不适合进仓；抽数只需要文本层里的
几行固定版式（工作面对、Uo、LPD、产品数据表、灯数汇总）。这份样例覆盖五项可抽指标，
UGR 故意不给眩光块——缺字段要能落 None 并在 verdict 标「未取证」。

字体混排的坑：fitz 内置 china-s 有中文与 ≥，但没有上标 ²；helv 有 ² 但没有 ≥。
所以按行选字体：含中文或 ≥ 用 china-s，否则 helv。换字体前先跑一遍本脚本末尾的自检。

用法：python tests/fixtures/make_sample_report_pdf.py
"""
from __future__ import annotations

from pathlib import Path

import fitz

LINES = [
    "DIALux evo 14 照明计算报表",
    "项目：会议室照明设计",
    "500.0 lx",
    "(≥ 300.0 lx)",
    "Uo (g1)",
    "0.60",
    "高度工作面",
    "0.85 m",
    "照明功率密度",
    "5.65 W/m²",
    "产品数据表",
    "CRI",
    "95",
    "色温",
    "4000 K",
    "Φ总数",
    "54160 lm",
    "P总数",
    "552 W",
]

HERE = Path(__file__).resolve().parent
OUT = HERE / "sample_report.pdf"


def _font_for(line: str) -> str:
    return "china-s" if ("≥" in line or any("\u4e00" <= ch <= "\u9fff" for ch in line)) else "helv"


def make(path: Path = OUT) -> Path:
    doc = fitz.open()
    page = doc.new_page()
    y = 80
    for line in LINES:
        page.insert_text((60, y), line, fontname=_font_for(line), fontsize=11)
        y += 18
    doc.save(str(path))
    doc.close()
    return path


if __name__ == "__main__":
    p = make()
    text = "".join(page.get_text() for page in fitz.open(str(p)))
    # 自检：五项规定文本必须原样留在文本层，否则抽数测试会以「样例坏了」的形式红
    for needle in ("500.0 lx", "(≥ 300.0 lx)", "5.65 W/m²", "CRI", "4000 K"):
        assert needle in text, f"样例缺文本：{needle!r}"
    print(f"{p}  {p.stat().st_size} B")
