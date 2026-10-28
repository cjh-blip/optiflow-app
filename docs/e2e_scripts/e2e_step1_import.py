"""真机端到端 step 1：STF 导入 DIALux 建壳（dialux.real.import_stf）。"""
import json
import os
import sys
import time

os.environ["GUANGSHU_REPO"] = r"D:\dev\dialux-compiler"
sys.path.insert(0, r"D:\dev\dialux-compiler")
sys.path.insert(0, r"D:\homework\optiflow-app\standalone\optiflow_repo\src")
sys.path.insert(0, r"D:\homework\optiflow-app\standalone")

import app_real  # noqa: E402  触发 dialux.real.* 注册
from optiflow.commands import call  # noqa: E402

STF = r"D:\tmp\e2e_B\room.stf"

steps = []
app_real.set_step_sink(lambda ev: steps.append(
    f"{float(ev.get('progress') or 0):5.1f}% {ev.get('title') or ev.get('name')} "
    f"{'OK' if ev.get('ok') else 'X'} {ev.get('detail') or ''}".strip()))

t0 = time.time()
try:
    r = call("dialux.real.import_stf", {"stf": STF})
    print("RESULT:", json.dumps(r, ensure_ascii=False)[:900])
except Exception as exc:
    print("EXCEPTION:", type(exc).__name__, str(exc)[:900])
print(f"elapsed {time.time()-t0:.1f}s")
print("--- steps ---")
for s in steps:
    print(" ", s)
