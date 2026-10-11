"""重打交接包：路径分隔符用正斜杠（macOS 的 unzip 才认得），顺带把 README/清单放进去。

用法：python rezip_handoff.py <out.zip>
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

SRC = Path(r"D:\homework\optiflow-app")
SKIP_DIRS = {"sdk", "work", "__pycache__", ".git", ".test-out"}


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"D:\homework\交接区\_给Mac_20261011_光枢_图纸导入_交接包_v2.zip")
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(SRC.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(SRC)
            if any(part in SKIP_DIRS for part in rel.parts):
                continue
            if rel.name.endswith(".pyc"):
                continue
            # 关键：arcname 显式用正斜杠
            z.write(p, arcname="/".join(rel.parts))
            count += 1
    with zipfile.ZipFile(out) as chk:
        assert chk.testzip() is None
        names = chk.namelist()
    bad = [n for n in names if "\\" in n]
    print(f"条目 {count} 个｜含反斜杠的条目 {len(bad)} 个（应为 0）｜{out.stat().st_size/1024:.0f} KB")
    for n in names[:10]:
        print("   ", n)
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
