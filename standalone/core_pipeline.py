# -*- coding: utf-8 -*-
"""核心流水线薄壳（解析 / 摘要 / 一条龙，从 core.py 拆出）。"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

from core_ctx import _core


def run_parser(
    dxf: str,
    dxf_lum: str | None,
    out_json: Path,
    ceil_h: float | None = None,
) -> dict:
    if ceil_h is None:
        ceil_h = _core.DEFAULT_CEIL_H
    out_json = Path(out_json)
    if out_json.suffix.lower() != ".json":                 # 入口校验：目录风格路径会被解析器当成目录，产出 <out>/<out名> 这种错位文件
        return {"ok": False,
                "error": f"out 要给 .json 文件路径（不是目录）：{out_json}，例如 D:\\work\\ir.json"}
    if not dxf:
        return {"ok": False, "error": "缺少房间布局图路径：dxf 是必填的"}
    if not Path(dxf).is_file():
        return {"ok": False, "error": f"图纸不存在或不是文件：{dxf}"}
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.unlink(missing_ok=True)                        # 先清旧件：否则解析失败会静默返回上一轮的结果
    cfg = json.loads(_core.CONFIG.read_text(encoding="utf-8"))
    cfg["default_ceil_h"] = float(ceil_h or _core.DEFAULT_CEIL_H)
    cfg_path = out_json.with_name(out_json.stem + "_cfg.json")
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    main_py = _core.REPO / "src" / "main.py"
    if not main_py.exists():
        return {"ok": False,
                "error": f"找不到解析器入口：{main_py}。\n"
                         f"请用 --repo 或环境变量 GUANGSHU_REPO 指向 dialux-compiler 仓库"}
    try:
        rel = str(Path(main_py).relative_to(_core.BUNDLE))
    except ValueError:
        rel = str(main_py)
    args = _core._script_cmd(rel, ["--dwg", dxf])
    if dxf_lum:
        args += ["--dwg-lighting", dxf_lum]
    args += ["--config", str(cfg_path), "--out", str(out_json), "--format", "ir"]
    r = _core._run(args)
    if r["code"] != 0 or not out_json.exists():             # 判据要看退出码：只看文件在不在会把上一轮的结果当成本次成功
        tail = (r["err"] or f"解析器退出码 {r['code']}，未产出 IR").strip()[-500:]
        return {"ok": False, "error": tail}
    return {"ok": True, "ir_path": str(out_json)}


def _is_furniture_space(s: dict) -> bool:
    """家具伪空间：环来的家具 name 前缀「家具_」，块引用来的 id 前缀 INSERT_/furniture_。"""
    name = str(s.get("name") or "")
    sid = str(s.get("id") or "")
    return name.startswith("家具_") or sid.startswith(("INSERT_", "furniture_"))


def room_of(ir: dict) -> dict | None:
    """单主房：先挑有灯位的 space；没有则先排除家具伪空间、再按面积最大选（面积同则比顶点数）。"""
    spaces = (ir.get("storeys") or [{}])[0].get("spaces") or []
    for s in spaces:
        if s.get("luminaires"):
            return s
    if not spaces:
        return None
    try:
        _core._ensure_optiflow_summary()
        from optiflow.geometry import polygon_area
    except Exception:  # noqa: BLE001 - 只兜导入失败：平台不可用时退回顶点数，不挡在一龙头上
        return max(spaces, key=lambda s: len(s.get("polygon") or []), default=None)
    real = [s for s in spaces if not _is_furniture_space(s)]
    pool = real or spaces
    return max(pool, key=lambda s: (polygon_area(s.get("polygon") or []),
                                    len(s.get("polygon") or [])),
               default=None)


def _platform_candidates() -> list:
    """平台仓候选：env → 包内快照 → 同级仓 → 兄弟目录里的一层。"""
    out = []
    env = os.environ.get("GUANGSHU_OPTIFLOW")
    if env:
        out.append(Path(env))
    out.append(_core.HERE / "optiflow_repo")          # 打包快照（M5，与两壳同名约定）
    out.append(_core.HERE.parent / "optiflow")        # 仓库同级（单仓/并列克隆）
    try:
        out.extend(sorted(_core.HERE.parent.glob("*/optiflow")))   # 兄弟目录一层（Mac 拆分仓）
    except OSError:
        pass
    return out


def _ensure_optiflow_summary() -> None:
    """让 `optiflow.plan_summary` 可 import（候选见 `_platform_candidates`）。"""
    try:
        if importlib.util.find_spec("optiflow.plan_summary") is not None:
            return
    except (ModuleNotFoundError, ValueError):
        pass
    for c in _core._platform_candidates():
        if c and (c / "src" / "optiflow").is_dir():
            sys.path.append(str(c / "src"))
            return
    raise RuntimeError(
        "找不到 optiflow 平台仓（摘要与七项检查的唯一口径在 plan_summary.summarize_ir）。"
        "设 GUANGSHU_OPTIFLOW 或把平台快照放进 standalone/optiflow_repo")


def summarize(ir: dict) -> dict:
    """薄壳：IR → 摘要，**只转调** `optiflow.plan_summary.summarize_ir`。"""
    _core._ensure_optiflow_summary()
    from optiflow.plan_summary import summarize_ir

    s = summarize_ir(ir)
    m = s["main_room"]
    f = s["furniture"]
    return {
        "ok": all(c["passed"] for c in s["checks"]),
        "room_count": s["room_count"],
        "rooms": [{"name": r["name"], "vertices": r["vertices"], "area_m2": r["area_m2"]}
                  for r in s["rooms"]],
        "area_total_m2": s["area_total_m2"],
        "room": {"name": m["name"], "points": m["points"], "area_m2": m["area_m2"],
                 "bbox_m": m["bbox_m"], "ceiling_h_m": m["ceiling_h_m"]},
        "furniture": {k: f[k] for k in ("count", "adopted", "excluded", "excluded_ids", "names")},
        "luminaires": dict(m["luminaires"]),
        "checks": [{"name": c["name"], "pass": bool(c["passed"]), "detail": c["detail"]}
                   for c in s["checks"]],
    }


def summary_line(r: dict) -> str:
    if not r.get("ok"):
        return f"解析失败：{r.get('error', '未知原因')}"
    f = r["furniture"]
    return (f"房间 {r['room']['points']} 点 / {r['room']['area_m2']} m² / 高 {r['room']['ceiling_h_m'] or '?'} m｜"
            f"家具候选 {f['count']} 件（采用 {f['adopted']}：排除 {f['excluded']} 件柜/架）｜"
            f"灯位 {r['luminaires']['total']} 个（线形 {r['luminaires']['linear']} + 点 {r['luminaires']['point']}）｜"
            f"完整性检查 {sum(1 for c in r['checks'] if c['pass'])}/{len(r['checks'])} 通过")


def run_all(
    dxf: str,
    dxf_lum: str | None,
    pdf: str | None,
    work: Path,
    ceil_h: float | None = None,
    steps: dict | None = None,
) -> dict:
    """一条龙（不碰界面的部分全自动）。"""
    if ceil_h is None:
        ceil_h = _core.DEFAULT_CEIL_H
    work.mkdir(parents=True, exist_ok=True)
    steps = steps or {}
    if steps.get("parse"):
        try:
            pr = steps["parse"](dxf=dxf, dxf_lum=dxf_lum, out=work / "ir.json", ceil_h=ceil_h)
            p, summary = {"ok": True, "ir_path": pr["ir_path"]}, pr.get("summary")
        except Exception as e:
            return {"ok": False, "step": "解析", "error": str(e)[-400:]}
    else:
        p = _core.run_parser(dxf, dxf_lum, work / "ir.json", ceil_h)
        if not p["ok"]:
            return {"ok": False, "step": "解析", **p}
        summary = None
    ir = json.loads(Path(p["ir_path"]).read_text(encoding="utf-8"))
    res = {"ok": True, "summary": summary or _core.summarize(ir)}
    ov = _core.make_overlay(dxf, p["ir_path"], work / "overlay.svg", dxf_lum)
    res["overlay"] = {"ok": ov["ok"], "path": ov.get("path"), "stats": ov.get("stats")}
    if steps.get("inputs"):
        try:
            res["inputs"] = {"ok": True, **steps["inputs"](ir=p["ir_path"], out_dir=work)}
        except Exception as e:
            res["inputs"] = {"ok": False, "error": str(e)[-400:]}
    else:
        res["inputs"] = _core.make_inputs(p["ir_path"], work)
    if pdf:
        rep = _core.extract_report(pdf, work / "report.html", work / "report.json")
        res["report"] = {"ok": rep["ok"], "html": rep.get("html"), "values": rep.get("values")}
    res["ok"] = all(res[k].get("ok", False) for k in ("overlay", "inputs") if k in res) and \
                (res.get("report", {}).get("ok", True))
    s = res["summary"]
    res["state"] = {
        "room_points": s["room"]["points"], "area_m2": s["room"]["area_m2"],
        "furniture": s["furniture"]["count"], "luminaires": s["luminaires"]["total"],
        "checks_passed": sum(1 for c in s["checks"] if c["pass"]), "checks_total": len(s["checks"]),
        "overlay_lines": (ov.get("stats") or {}).get("lines"),
        "models": res["inputs"].get("models"),
        **({"report_fields": len(res.get("report", {}).get("values") or {})} if pdf else {}),
    }
    res["evidence"] = {
        "inputs": {"dxf": dxf, "dxf_lum": dxf_lum, "pdf": pdf, "ceil_h": ceil_h},
        "artifacts": {"ir": p["ir_path"], "overlay": res["overlay"].get("path"),
                      "stf": res["inputs"].get("stf"),
                      **({"report_html": res.get("report", {}).get("html")} if pdf else {})},
    }
    return res
