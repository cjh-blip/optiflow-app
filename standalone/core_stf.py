# -*- coding: utf-8 -*-
"""STF 导出、室内语境合并与核对图生成（从 core.py 拆出）。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from core_ctx import _core

CIRCLE_R_CM = 7.6
RECT_W_MM, RECT_H_MM = 1555.0, 300.0


def _f3(v) -> str:
    return f"{round(float(v), 3):g}"


def _f_lum(v) -> str:
    """灯位坐标保留 0.1 mm：落灯的判据是「与图纸逐位一致」（<1 mm）。"""
    text = f"{round(float(v), 4):.4f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


#: 图纸符号末尾的逐盏序号：``CIRCLE-r7.6-7`` 与 ``-8`` 是同一类灯。
_LUM_SEQ_SUFFIX = re.compile(r"-\d+$")
#: STF 的 ``LumN=名字`` 是纯文本键，冒号/空格/括号在 DIALux 侧会被吃掉或截断。
_LUM_NAME_BAD = re.compile(r"[^0-9A-Za-z._\-\u4e00-\u9fff]+")


def lum_symbol_base(symbol) -> str:
    """去掉图纸符号末尾的序号。**分组规则只此一份**（app 的落灯方案也调它）。"""
    return _LUM_SEQ_SUFFIX.sub("", str(symbol or "")).strip()


def lum_name_for(lum: dict, index: int = 1) -> str:
    """STF 占位灯名：按型号归并，但**不跟目标型号同名**。"""
    raw = str(lum.get("model") or "").strip()
    if not raw:
        raw = lum_symbol_base(lum.get("symbol"))
    if not raw:
        raw = (f"RECT-{RECT_W_MM:.1f}x{RECT_H_MM:.1f}" if lum.get("kind") == "linear"
               else f"CIRCLE-r{CIRCLE_R_CM}")
    token = _LUM_NAME_BAD.sub("_", raw).strip("_")
    src = f"GS_SRC_{token or f'Lum{index}'}"
    return src[:48]


def build_stf(room_name, polygon, ceil_h, lamps, project_name="optiflow_plan", date_str=None) -> str:
    import datetime
    L = ["[VERSION]", "STFF=1.0", "Progname=optiflow-core", "Progvers=0.1", "",
         "[PROJECT]", f"Name={project_name}",
         f"Date={date_str or datetime.date.today().isoformat()}",
         "Planer=optiflow-core", "Description=", "NrRooms=1", "Room1=ROOM.R1", "",
         "[ROOM.R1]", f"Name={room_name or 'ROOM'}", f"Description={room_name or 'ROOM'}",
         f"Height={_f3(ceil_h)}", f"NrPoints={len(polygon)}"]
    for i, p in enumerate(polygon):
        L.append(f"Point{i+1}={_f3(p[0])} {_f3(p[1])} 0")
    for i, r in enumerate(lamps):
        lines_name = lum_name_for(r, i + 1)
        L += [f"Lum{i+1}={lines_name}",
              f"Lum{i+1}.Pos={_f_lum(r['x'])} {_f_lum(r['y'])} {_f_lum(r.get('z') or ceil_h)}",
              f"Lum{i+1}.Rot=0 0 0"]
    L += ["NrStruct=0", f"NrLums={len(lamps)}", "NrFurns=0"]
    return "\n".join(L) + "\n"


def build_stf_rooms(rooms, project_name="optiflow_plan", date_str=None, trace=None) -> str:
    """多房间 STF：`NrRooms` 按实际房间数写，每房一段 `[ROOM.Rn]`。"""
    import datetime

    n = len(rooms)
    if n == 0:
        raise ValueError("STF 至少要有一个房间")
    L = ["[VERSION]", "STFF=1.0", "Progname=optiflow-core", "Progvers=0.1", "",
         "[PROJECT]", f"Name={project_name}",
         f"Date={date_str or datetime.date.today().isoformat()}",
         "Planer=optiflow-core", "Description=", f"NrRooms={n}"]
    L += [f"Room{i + 1}=ROOM.R{i + 1}" for i in range(n)]
    L.append("")
    for idx, room in enumerate(rooms, start=1):
        name = room.get("name") or f"ROOM{idx}"
        poly = room.get("polygon") or []
        lamps = room.get("lamps") or []
        ceil_h = room.get("ceil_h") or _core.DEFAULT_CEIL_H
        L += [f"[ROOM.R{idx}]", f"Name={name}", f"Description={name}",
              f"Height={_f3(ceil_h)}"]
        refl = room.get("reflectances") or {}
        for r_key, stf_key in (("ceiling", "R_Ceiling"), ("wall", "R_Wall"), ("floor", "R_Floor")):
            if r_key in refl and refl[r_key] is not None:
                L.append(f"{stf_key}={_f3(refl[r_key])}")
        L.append(f"NrPoints={len(poly)}")
        L += [f"Point{i + 1}={_f3(p[0])} {_f3(p[1])} 0" for i, p in enumerate(poly)]
        for i, r in enumerate(lamps):
            lum_name = lum_name_for(r, i + 1)
            z = r.get("z") or ceil_h
            rot = r.get("rotation") or (0.0, 0.0, 0.0)
            if isinstance(rot, (int, float)):
                rot = (0.0, 0.0, float(rot))
            rot_t = tuple(float(v) for v in rot)
            if len(rot_t) != 3:
                rot_t = (0.0, 0.0, 0.0)
            L += [f"Lum{i + 1}={lum_name}",
                  f"Lum{i + 1}.Pos={_f_lum(r['x'])} {_f_lum(r['y'])} {_f_lum(z)}",
                  f"Lum{i + 1}.Rot={_f3(rot_t[0])} {_f3(rot_t[1])} {_f3(rot_t[2])}"]
            if trace is not None:
                trace.append({"room": str(name), "index": i + 1, "name": lum_name,
                              "symbol": str(r.get("symbol") or ""),
                              "kind": str(r.get("kind") or ""),
                              "model": str(r.get("model") or ""),
                              "x": float(r["x"]), "y": float(r["y"]), "z": float(z)})
        L += ["NrStruct=0", f"NrLums={len(lamps)}", "NrFurns=0", ""]
    return "\n".join(L)


def _lamp_plan_models_from(plan: dict) -> dict:
    """方案（已解析的 dict）→ ``{(空间 id 或名, 去序号符号, 类型): 型号}``。"""
    out: dict = {}
    for g in plan.get("groups") or []:
        model = str(g.get("model") or g.get("sku") or "").strip()
        space = str(g.get("space") or "").strip()
        if not model or not space:
            continue
        out[(space, str(g.get("symbol") or "").strip(),
             str(g.get("kind") or "").lower())] = model
    return out


def _lamp_plan_models(out_dir: Path) -> dict:
    """落灯方案 → ``{(空间 id 或名, 去序号符号, 类型): 型号}``。"""
    path = Path(out_dir) / "lamp_plan.json"
    if not path.is_file():
        return {}
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return _lamp_plan_models_from(plan)


def _lamp_model_of(lum: dict, space: dict, plan_models: dict) -> str:
    """一盏灯配哪个型号：方案里按「空间 + 去序号符号 + 类型」查。"""
    base = lum_symbol_base(lum.get("symbol"))
    kind = str(lum.get("kind") or "").lower()
    return (plan_models.get((str(space.get("id") or ""), base, kind))
            or plan_models.get((str(space.get("name") or ""), base, kind))
            or "")


def stf_rooms_from_ir(ir: dict, plan_models: dict | None = None) -> list[dict]:
    """IR → build_stf_rooms 的入参（全量房间，排除家具伪空间）。"""
    _core._ensure_optiflow_summary()
    from optiflow.interior_context import extract_room_reflectances, resolve_luminaire_z

    plan_models = plan_models or {}
    rooms_raw = [s for s in (ir.get("storeys") or [{}])[0].get("spaces") or []
                 if not _core._is_furniture_space(s) and len(s.get("polygon") or []) >= 3]
    if not rooms_raw:
        rooms_raw = [_core.room_of(ir) or {}]
    out = []
    for s in rooms_raw:
        ceil_h = s.get("ceil_h") or (s.get("luminaires") or [{}])[0].get("z") or _core.DEFAULT_CEIL_H
        zones = s.get("ceiling_zones") or []
        lamps_out = []
        for lum in s.get("luminaires") or []:
            z_val = resolve_luminaire_z(lum, s, float(ceil_h))[0] if zones else lum.get("z")
            item = {
                "kind": lum.get("kind"),
                "x": lum.get("x"),
                "y": lum.get("y"),
                "z": z_val,
                "symbol": lum.get("symbol"),
                "model": _lamp_model_of(lum, s, plan_models),
            }
            if lum.get("rotation") is not None:
                item["rotation"] = lum.get("rotation")
            lamps_out.append(item)
        room_entry: dict = {
            "name": s.get("name"),
            "polygon": [(p[0], p[1]) for p in s.get("polygon") or []],
            "ceil_h": ceil_h,
            "lamps": lamps_out,
        }
        refl = extract_room_reflectances(s)
        if refl:
            room_entry["reflectances"] = refl
        out.append(room_entry)
    return out


def merge_interior(
    ir_path: str | Path,
    interior_source: str | Path | dict,
    out_ir_path: str | Path | None = None,
) -> dict:
    """把 interior.json（门窗/分区吊顶挂高 Z/表面反射比）合并进 IR 并可选落盘。"""
    _core._ensure_optiflow_summary()
    from optiflow.interior_context import extract_room_reflectances, merge_interior_context

    ir_p = Path(ir_path).expanduser()
    ir = json.loads(ir_p.read_text(encoding="utf-8"))
    if isinstance(interior_source, dict):
        interior = interior_source
    else:
        interior = json.loads(Path(interior_source).expanduser().read_text(encoding="utf-8"))
    merged = merge_interior_context(ir, interior)
    if out_ir_path is not None:
        out_p = Path(out_ir_path).expanduser()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")

    spaces = [
        sp for st in (merged.get("storeys") or [])
        for sp in (st.get("spaces") or [])
        if not _core._is_furniture_space(sp)
    ]
    sp0 = spaces[0] if spaces else {}
    z_levels = sorted({
        round(float(lum["z"]), 3)
        for sp in spaces
        for lum in (sp.get("luminaires") or [])
        if lum.get("z") is not None
    })
    return {
        "ok": True,
        "ir": merged,
        "summary": {
            "openings": len(sp0.get("openings") or []),
            "ceiling_zones": len(sp0.get("ceiling_zones") or []),
            "reflectances": extract_room_reflectances(sp0),
            "z_levels": z_levels,
        },
    }


def make_inputs(ir_path: str, out_dir: Path, *, interior_path: str | Path | None = None) -> dict:
    """出 STF + 家具模型 + 合并网格 + 落位计划（复用已验证的两个生成器）"""
    out_dir.mkdir(parents=True, exist_ok=True)
    ir = json.loads(Path(ir_path).read_text(encoding="utf-8"))
    interior_applied = False
    cand_interior = Path(interior_path).expanduser() if interior_path else (out_dir / "interior.json")
    if cand_interior.is_file():
        _core._ensure_optiflow_summary()
        from optiflow.interior_context import merge_interior_context

        interior_data = json.loads(cand_interior.read_text(encoding="utf-8"))
        ir = merge_interior_context(ir, interior_data)
        interior_applied = True
    plan_models = _lamp_plan_models(out_dir)

    trace: list[dict] = []
    stf = build_stf_rooms(stf_rooms_from_ir(ir, plan_models), trace=trace)
    stf_path = out_dir / "room.stf"
    stf_path.write_text(stf, encoding="utf-8")

    names = sorted({t["name"] for t in trace})
    trace_path = stf_path.with_name("stf_luminaires.json")
    trace_path.write_text(json.dumps({
        "kind": "stf_luminaires",
        "note": ("灯名只表达型号（同型号共用同名，DIALux 才会归并成一个原型）；"
                 "这一页是「名字 ↔ 原 DXF 符号 ↔ 坐标」的回溯表。"),
        "stf": stf_path.name,
        "names": names,
        "models": sorted({t["model"] for t in trace if t["model"]}),
        "model_missing": sum(1 for t in trace if not t["model"]),
        "lamps": trace,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    furn_dir = out_dir / "furniture"
    furn_dir.mkdir(parents=True, exist_ok=True)
    r1 = _core._run(_core._script_cmd("tools/make_all_furniture.py", [ir_path, str(furn_dir)]))
    r2 = _core._run(_core._script_cmd("tools/make_combined_mesh.py", [ir_path, str(furn_dir / "combined.3ds")]))
    manifest = None
    mp = furn_dir / "cad_items_manifest.json"
    if mp.exists():
        manifest = json.loads(mp.read_text(encoding="utf-8"))
    return {"ok": r1["code"] == 0 and r2["code"] == 0, "stf": str(stf_path),
            "prototypes": len(names), "lamp_names": names,
            "stf_trace": str(trace_path),
            "models": len(manifest.get("items", [])) if manifest else 0,
            "interior_applied": interior_applied,
            "furniture_dir": str(furn_dir), "placement": str(mp) if mp.exists() else None,
            "error": (r1["err"] or r2["err"]).strip()[-300:] if (r1["code"] or r2["code"]) else None}


def make_overlay_png(dxf: str, ir_path: str, out_png: Path, dxf_lum: str | None = None) -> dict:
    """核对图的 PNG 版（原生窗口用；网页版仍走 make_overlay 出 SVG）。几何计算复用 overlay.py。"""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    args = _core._script_cmd("tools/overlay_png.py",
                             ["--dxf", dxf, "--ir", ir_path, "--out", str(out_png)])
    if dxf_lum:
        args += ["--lum", dxf_lum]
    r = _core._run(args)
    if not out_png.exists():
        return {"ok": False, "error": (r["err"] or r["out"] or "overlay_png 生成失败").strip()[-300:]}
    return {"ok": True, "path": str(out_png)}


def make_overlay(dxf: str, ir_path: str, out_svg: Path, dxf_lum: str | None = None) -> dict:
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    args = _core._script_cmd("tools/overlay.py", ["--dxf", dxf, "--ir", ir_path, "--out", str(out_svg)])
    if dxf_lum:
        args += ["--lum", dxf_lum]
    r = _core._run(args)
    if not out_svg.exists():
        return {"ok": False, "error": (r["err"] or "overlay 生成失败").strip()[-300:]}
    stats = {}
    try:
        stats = json.loads(r["out"].strip().splitlines()[-1])
    except (ValueError, IndexError):
        pass
    return {"ok": True, "svg": out_svg.read_text(encoding="utf-8"), "path": str(out_svg), "stats": stats}
