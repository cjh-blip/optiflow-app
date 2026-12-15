"""文件选择器子任务：打包版经 ``exe --tool tools/pick_file.py --kind <kind>`` 分发。

弹 Windows 原生文件选择对话框，把所选路径打到 stdout；用户取消 → 打空行。
对话框必须由独立进程持有（HTTP handler 线程里建 Tk 会有主线程坑），
所以父进程用子进程方式调用本脚本。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

KINDS = {
    "dxf": ("选房间布局图（DXF）", [("DXF 图纸", "*.dxf"), ("所有文件", "*.*")]),
    "dxf_lum": ("选灯具布置图（DXF）", [("DXF 图纸", "*.dxf"), ("所有文件", "*.*")]),
    "pdf": ("选 DIALux 报告（PDF）", [("PDF 报告", "*.pdf"), ("所有文件", "*.*")]),
    "ies": ("选灯型号配光文件（IES）", [("IES 配光", "*.ies"), ("所有文件", "*.*")]),
    "evo": ("选 DIALux 工程（evo）", [("DIALux 工程", "*.evo"), ("所有文件", "*.*")]),
}


def main() -> int:
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", default="dxf")
    a = ap.parse_args()

    if "GS_PICK_FAKE" in os.environ:  # 自动化测试通道：不弹对话框（空串模拟取消）
        fake = os.environ.get("GS_PICK_FAKE") or ""
        print(json.dumps({"ok": True, "path": fake}, ensure_ascii=False), flush=True)
        return 0

    title, filetypes = KINDS.get(a.kind, KINDS["dxf"])
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        path = filedialog.askopenfilename(title=title, filetypes=filetypes)
    finally:
        try:
            root.destroy()
        except Exception:
            pass
    print(json.dumps({"ok": True, "path": path or ""}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
