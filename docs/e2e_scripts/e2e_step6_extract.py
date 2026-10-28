"""真机端到端 step 6：刚从 DIALux 导出的报表 → 结果包（六项指标）。"""
import json
import os
import sys

sys.path.insert(0, r"D:\homework\optiflow-app\standalone\optiflow_repo\src")

from optiflow.adapters.dialux.report import extract  # noqa: E402

PDF = r"D:\tmp\e2e_B\report.pdf"
r = extract(PDF)

wp = r.get("workplane") or {}
ill = wp.get("illuminance") or {}
me = r.get("metrics_extra") or {}
print("== 六项指标（从刚导出的 DIALux 报表抽出）==")
print("  维持平均照度 E :", ill.get("avg_lx"), "lx")
print("  照度均匀度 Uo  :", ill.get("uniformity_u0"))
print("  眩光 UGR       :", [u.get("ugr_max") for u in (wp.get("ugr") or [])] or None)
print("  显色指数 Ra    :", me.get("ra"))
print("  相关色温 CCT   :", me.get("cct_k"))
print("  功率密度 LPD   :", me.get("lpd_w_m2"))
print("  灯具总功率     :", me.get("power_total_w"), "W")
print("  房间面积       :", [(x.get("id"), x.get("area_m2")) for x in (r.get("rooms") or [])])
print("  missing        :", r.get("_missing"))
print("  灯具条数       :", len(r.get("luminaires") or []))
for lum in (r.get("luminaires") or [])[:4]:
    print("    -", lum.get("name") or lum.get("model"), "|", lum.get("count"), "件 |",
          lum.get("power_w"), "W |", lum.get("flux_lm"), "lm")

out = r"D:\tmp\e2e_B\package.json"
with open(out, "w", encoding="utf-8") as f:
    json.dump(r, f, ensure_ascii=False, indent=2)
print("saved:", out)
