"""用真机 PDF 打缺陷 3 的触发分支。

背景：dev-state 待办 c —— 「2 页摘要版拿不到 UGR/Ra/CCT」与 4c5a50a 的摘要行兜底
结论相冲，疑与快照分叉同源。本脚本用真机报表（有「眩光评估」行、无眩光块）
走 extract() 坐标路径，看产物内那份代码是否真的兜底出 source=summary。

用法：python verify_ugr_realpdf.py <optiflow源码根> <pdf路径>
"""

import json
import sys


def main() -> int:
    if len(sys.argv) < 3:
        print("用法: verify_ugr_realpdf.py <optiflow源码根> <pdf路径>", file=sys.stderr)
        return 2
    root, pdf = sys.argv[1], sys.argv[2]
    sys.path.insert(0, root)

    from optiflow.adapters.dialux import report as rep  # noqa: E402

    res = rep.extract(pdf)
    workplane = (res.get("workplane") or {}) if isinstance(res, dict) else {}
    extra = (res.get("metrics_extra") or {}) if isinstance(res, dict) else {}
    out = {
        "module_file": getattr(rep, "__file__", "?"),
        "pdf": pdf,
        "ugr": workplane.get("ugr"),
        "metrics_extra": {
            "cct_k": extra.get("cct_k"),
            "cct_mixed_k": extra.get("cct_mixed_k"),
            "ra": extra.get("ra"),
            "lpd_w_m2": extra.get("lpd_w_m2"),
        },
        "metrics_keys": sorted(extra.keys()),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
