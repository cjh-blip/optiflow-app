"""真机端到端 step 3：lamp.send 把选好的 IES 逐个送进 DIALux。"""
import json
import os
import sys
import time

os.environ["GUANGSHU_REPO"] = r"D:\dev\dialux-compiler"
sys.path.insert(0, r"D:\dev\dialux-compiler")
sys.path.insert(0, r"D:\homework\optiflow-app\standalone\optiflow_repo\src")
sys.path.insert(0, r"D:\homework\optiflow-app\standalone")

import app_real  # noqa: E402
import lamp_pick  # noqa: E402

PICK = r"D:\tmp\e2e_B\lum_pick.json"

steps = []
app_real.set_step_sink(lambda ev: steps.append(
    "{}% {} {} {}".format(float(ev.get("progress") or 0),
                          ev.get("title") or ev.get("name"),
                          "OK" if ev.get("ok") else "X",
                          ev.get("detail") or "")))

t0 = time.time()
try:
    r = lamp_pick.send(PICK)
    print("ok:", r.get("ok"))
    print(json.dumps(r, ensure_ascii=False)[:1200])
except Exception as exc:
    print("EXCEPTION:", type(exc).__name__, str(exc)[:1200])
print("elapsed {:.1f}s".format(time.time() - t0))
print("--- steps ---")
for s in steps[-30:]:
    print(" ", s)
