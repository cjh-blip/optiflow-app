# -*- coding: utf-8 -*-
"""重建测试用最小国标样例 PDF（tests/fixtures/sample_std.pdf）。

为什么手造：真实国标 PDF 有版权、几十页，不适合进仓；条文入库只需要「条款号 + 正文 +
页码」三样。这份样例两页四条，覆盖「3.1.1 形式条款号」「跨行正文」「同一页多条」，
第 2 页的条款用来验证页码不是恒等于 1。

字体为什么用 fitz 的 china-s：跨平台、不依赖系统字体路径。代价是它没有 ToUnicode，
pypdf 抽出来是乱码，正好用来验证入库实现的「pypdf 失败退回 fitz」兜底路径；真实国标
PDF（Word 导出，带 ToUnicode）仍走 pypdf 主路。

用法：python tests/fixtures/make_sample_std_pdf.py
"""
from __future__ import annotations

from pathlib import Path

import fitz

PAGES = [
    [
        "3.1.1 会议室照明标准值",
        "会议室照度标准值不应低于 300 lx，照度均匀度不应低于 0.60。",
        "3.1.2 走道照明标准值",
        "走道照度标准值不应低于 100 lx。",
    ],
    [
        "3.2.1 眩光限制",
        "会议室统一眩光值 UGR 不应大于 19。",
        "4.1.1 显色指数",
        "长期工作或停留的房间 Ra 不应低于 80。",
    ],
]

HERE = Path(__file__).resolve().parent
OUT = HERE / "sample_std.pdf"


def make(path: Path = OUT) -> Path:
    doc = fitz.open()
    for lines in PAGES:
        page = doc.new_page()
        y = 80
        for line in lines:
            page.insert_text((60, y), line, fontname="china-s", fontsize=11)
            y += 24
    doc.save(str(path))
    doc.close()
    return path


if __name__ == "__main__":
    p = make()
    print(f"{p}  {p.stat().st_size} B")
