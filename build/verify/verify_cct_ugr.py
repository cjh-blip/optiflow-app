"""缺陷 2/3 触发分支验证：同一组输入，分别喂给平台仓与产物内的 report.py。

用法：
    python verify_cct_ugr.py <optiflow源码根>

输出 JSON，供两路结果对比。设计要点：
- 输入必须精确打到缺陷的触发分支（混色温 / 无眩光块只有摘要行）
- 不依赖真实 PDF，纯文本路径（parse_report_text 就是为这种用法准备的）
"""

import json
import sys

CASES = {
    # 缺陷 2：混装色温（2700 + 4000）
    "mixed_cct": "产品数据表\n色温\n2700 K\n色温\n4000 K\n",
    # 缺陷 2 反向：单一色温不该产生 mixed 列表
    "single_cct": "产品数据表\n色温\n4000 K\n",
    # 缺陷 3：无眩光块、只有摘要表一行眩光评估
    "summary_ugr": "眩光评估\n12.1\n",
    # 缺陷 3 反向：词汇表解释性文字不该造假 UGR
    "glossary_no_ugr": "眩光评估：统一眩光评价值，越低越好。\n",
    # 缺陷 3 优先级：有眩光块时摘要行不得混出（块格式照真机样，不用仿真缩写）
    "panel_beats_summary": (
        "计算点 2 (RUG)\n最大眩光值在\n135°\n最大\n17.4\n目标\n≤ 19.0\n"
        "观察范围\n0° - 360°\n间距\n15°\n高度\n1.200 m\n索引\nCP2\n"
        "\n眩光评估\n9.9\n"
    ),
}


def main() -> int:
    if len(sys.argv) < 2:
        print("用法: verify_cct_ugr.py <optiflow源码根>", file=sys.stderr)
        return 2
    root = sys.argv[1]
    sys.path.insert(0, root)

    from optiflow.adapters.dialux import report as rep  # noqa: E402

    out = {
        "module_file": getattr(rep, "__file__", "?"),
        "cases": {},
    }
    for name, text in CASES.items():
        try:
            r = rep.parse_report_text(text)
            me = r.get("metrics_extra") or {}
            ugr = (r.get("workplane") or {}).get("ugr")
            out["cases"][name] = {
                "cct_k": me.get("cct_k"),
                "cct_mixed_k": me.get("cct_mixed_k"),
                "ugr": ugr,
            }
        except Exception as e:  # noqa: BLE001
            out["cases"][name] = {"error": f"{type(e).__name__}: {e}"}

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
