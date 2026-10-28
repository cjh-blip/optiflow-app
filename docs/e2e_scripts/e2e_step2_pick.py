"""真机端到端 step 2：lamp.pick 选灯 → 输出 lum_pick.json。"""
import json
import os
import sys

os.environ["GUANGSHU_REPO"] = r"D:\dev\dialux-compiler"
sys.path.insert(0, r"D:\dev\dialux-compiler")
sys.path.insert(0, r"D:\homework\optiflow-app\standalone\optiflow_repo\src")
sys.path.insert(0, r"D:\homework\optiflow-app\standalone")

import lamp_pick  # noqa: E402

IR = r"D:\tmp\e2e_B\ir.json"
LIB = r"D:\tmp\e2e_B\lamp_lib.json"
OUT = r"D:\tmp\e2e_B\lum_pick.json"

res = lamp_pick.pick(ir_path=IR, criteria={"lamp_lib": LIB, "E_avg": 500, "UGR": 19})
print("ok:", res.get("ok"))
if not res.get("ok"):
    print("error:", res.get("error"))
else:
    print("library:", res.get("library"))
    for it in res["luminaires"]:
        print("  room={} area={} 目标={}lx 选了 {} 件 {} ({} lm) ies={}".format(
            it["room_name"], it["room_area_m2"], it["target_lux"],
            it["count"], it["name"], it["flux"], os.path.basename(it["ies_path"])))
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print("saved:", OUT)
