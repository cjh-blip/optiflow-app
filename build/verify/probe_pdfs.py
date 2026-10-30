import os
import sys

try:
    import fitz
except Exception as e:  # noqa: BLE001
    print("no fitz:", e)
    raise SystemExit(0)

targets = [
    r"D:\homework\optiflow-app\standalone\work\e22_1\run1_report.pdf",
    r"D:\homework\optiflow-app\standalone\work\e2_5\report.pdf",
    r"D:\homework\optiflow-app\tests\fixtures\sample_report.pdf",
    r"D:\homework\optiflow-app\tests\fixtures\sample_std.pdf",
]

for p in targets:
    if not os.path.exists(p):
        print(f"{os.path.basename(p):26} MISSING")
        continue
    try:
        d = fitz.open(p)
        alltext = "".join(pg.get_text() for pg in d)
        has_glare = "眩光评估" in alltext
        has_rug = "(RUG)" in alltext
        has_cct = "色温" in alltext
        n_k = alltext.count(" K\n")
        print(
            f"{os.path.basename(p):26} pages={d.page_count:3} "
            f"glare_line={has_glare} rug_block={has_rug} cct={has_cct} K_count={n_k}"
        )
        d.close()
    except Exception as e:  # noqa: BLE001
        print(f"{os.path.basename(p):26} ERR {e}")
