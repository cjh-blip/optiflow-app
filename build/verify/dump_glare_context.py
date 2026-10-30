"""抠出真机 PDF 里「眩光评估」附近的原文，判断正则该不该匹配。"""

import os
import re
import sys

import fitz

pdfs = sys.argv[1:] or [
    r"D:\homework\optiflow-app\standalone\work\e22_1\run1_report.pdf",
    r"D:\homework\optiflow-app\standalone\work\e2_5\report.pdf",
]

for p in pdfs:
    if not os.path.exists(p):
        print(f"--- {p} MISSING ---")
        continue
    print(f"\n{'=' * 70}\n{os.path.basename(p)}\n{'=' * 70}")
    d = fitz.open(p)
    for pno in range(d.page_count):
        text = d[pno].get_text()
        for m in re.finditer("眩光", text):
            s = max(0, m.start() - 60)
            frag = text[s : m.start() + 160]
            frag = frag.replace("\n", " | ")
            print(f"  p{pno + 1}: …{frag}…")
    d.close()
