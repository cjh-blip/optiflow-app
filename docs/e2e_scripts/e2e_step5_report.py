"""真机端到端 step 5：dialux.real.export_report —— 打印报表到 PDF 并提文本层。"""
import json
import os
import sys
import time

os.environ["GUANGSHU_REPO"] = r"D:\dev\dialux-compiler"
sys.path.insert(0, r"D:\dev\dialux-compiler")
sys.path.insert(0, r"D:\homework\optiflow-app\standalone\optiflow_repo\src")
sys.path.insert(0, r"D:\homework\optiflow-app\standalone")

import app_real  # noqa: E402
from optiflow.commands import call  # noqa: E402

PDF = r"D:\tmp\e2e_B\report.pdf"

steps = []
app_real.set_step_sink(lambda ev: steps.append(
    "{}% {} {} {}".format(float(ev.get("progress") or 0),
                          ev.get("title") or ev.get("name"),
                          "OK" if ev.get("ok") else "X",
                          (ev.get("detail") or "")[:140])))

t0 = time.time()
try:
    r = call("dialux.real.export_report", {"pdf": PDF})
    print("RESULT:", json.dumps(r, ensure_ascii=False)[:900])
except Exception as exc:
    print("EXCEPTION:", type(exc).__name__, str(exc)[:1500])
print("elapsed {:.1f}s".format(time.time() - t0))
print("--- steps ---")
for s in steps:
    print(" ", s)
