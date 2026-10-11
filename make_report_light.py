"""从 31 页同源报告里抽出「给老师看的轻版」：选页 + 两种体积。

① 选页版：保留文本层（可搜索），garbage/deflate 压一压
② 栅格版：每页 150 dpi 图 → 体积小、排版保真、但不可搜

用法：python make_report_light.py
"""
from __future__ import annotations

import json
from pathlib import Path

import fitz

SRC = Path(r"D:\dev\dialux-compiler\build\reports\208_v33_report.pdf")
OUT = Path(r"D:\homework\交接区")

# 选页：封面 / 灯具列表 / 产品数据表 / 计算元件(工作面) / 摘要
PAGES = [1, 6, 7, 14, 16]


def main() -> int:
    doc = fitz.open(str(SRC))
    total = doc.page_count
    keep = [p for p in PAGES if 1 <= p <= total]

    # ① 选页版
    sel = fitz.open()
    for p in keep:
        sel.insert_pdf(doc, from_page=p - 1, to_page=p - 1)
    p1 = OUT / "_给老师_结果页_轻版_可搜索.pdf"
    sel.save(str(p1), garbage=4, deflate=True, clean=True)
    sel.close()

    # ② 栅格版（150 dpi）
    out2 = fitz.open()
    for p in keep:
        page = doc[p - 1]
        pix = page.get_pixmap(dpi=150)
        img = fitz.open("pdf", pix.pdfocr_tobytes() if False else pix.tobytes("jpeg"))
        rect = fitz.Rect(0, 0, pix.width * 72 / 150, pix.height * 72 / 150)
        np = out2.new_page(width=rect.width, height=rect.height)
        np.insert_image(rect, stream=pix.tobytes("jpeg", jpg_quality=78))
        img.close()
    p2 = OUT / "_给老师_结果页_轻版_图片.pdf"
    out2.save(str(p2), garbage=4, deflate=True)
    out2.close()
    doc.close()

    print(json.dumps({"ok": True, "total_pages": total, "kept": keep,
                      "searchable_pdf": str(p1), "searchable_kb": round(p1.stat().st_size / 1024),
                      "image_pdf": str(p2), "image_kb": round(p2.stat().st_size / 1024)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
