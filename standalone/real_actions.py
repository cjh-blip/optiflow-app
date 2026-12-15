# -*- coding: utf-8 -*-
"""真机动作处理器（13 个 `_cmd_*` handler，从 app_real.py 拆出）。"""
from __future__ import annotations

from typing import Any, Dict, Optional

from real_runtime import _ar


def _cmd_import_stf(*, stf: str) -> Dict[str, Any]:
    rec = _ar._run("import_stf", {"stf": stf,
                                  "target_pid": int(_ar._ACTIVE.get("dialux_pid") or 0)})
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "stf": d.get("stf"),
            "state": {"steps": d.get("steps")},
            "evidence": {"inputs": {"stf": stf}}}


def _cmd_place_luminaires(*, ies: str, prototype_name: Optional[str] = None,
                          count_x: Optional[int] = None,
                          count_y: Optional[int] = None) -> Dict[str, Any]:
    rec = _ar._run("place_luminaires", {"ies": ies, "prototype_name": prototype_name,
                                        "count_x": count_x, "count_y": count_y})
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "ies": d.get("ies"),
            "state": {"steps": d.get("steps")},
            "evidence": {"inputs": {"ies": ies, "prototype_name": prototype_name,
                                    "count_x": count_x, "count_y": count_y}}}


def _cmd_replace_luminaires(*, ies: str, source_prototype: str,
                            prototype_name: Optional[str] = None,
                            source_count: Optional[int] = None,
                            source_ordinal: Optional[int] = None,
                            assume_selected: bool = False,
                            scope: str = "all") -> Dict[str, Any]:
    rec = _ar._run("replace_luminaires", {
        "ies": ies, "source_prototype": source_prototype,
        "source_count": source_count,
        "source_ordinal": source_ordinal,
        "assume_selected": bool(assume_selected),
        "prototype_name": prototype_name, "scope": scope})
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "ies": d.get("ies"),
            "scope": d.get("scope"),
            "state": {"steps": d.get("steps"), "scope": d.get("scope")},
            "evidence": {"inputs": {"ies": ies,
                                    "source_prototype": source_prototype,
                                    "prototype_name": prototype_name,
                                    "scope": scope}}}


def _cmd_launch_dialux(*, evo: str = "") -> Dict[str, Any]:
    """启动 DIALux（可选打开工程），等到主界面或工程就绪才算成。"""
    evo_str = str(evo or "").strip()
    rec = _ar._run("launch_dialux", {"evo": evo_str})
    d = rec.get("data") or {}
    if d.get("pid"):
        _ar._ACTIVE["dialux_pid"] = int(d["pid"])
    return {"pid": d.get("pid"), "frame": d.get("frame"), "evo": d.get("evo"),
            "mode": d.get("mode"),
            "steps": d.get("steps"),
            "state": {"pid": d.get("pid"), "frame": d.get("frame")},
            "evidence": {"inputs": {"evo": evo_str}}}


def _cmd_calculate(*, timeout_s: Any = None, process_name: Any = None) -> Dict[str, Any]:
    """触发一次计算并等结果就绪。"""
    params: Dict[str, Any] = {"target_pid": int(_ar._ACTIVE.get("dialux_pid") or 0)}
    if timeout_s:
        params["timeout_s"] = timeout_s
    if process_name:
        params["process_name"] = process_name
    rec = _ar._run("calculate", params)
    d = rec.get("data") or {}
    return {"via": d.get("via"), "steps": d.get("steps"),
            "state": {"via": d.get("via")},
            "evidence": {"inputs": params}}


def _cmd_import_luminaire(*, ies: str) -> Dict[str, Any]:
    """只把型号导入工程灯具目录（不排布、不保存）——坐标落灯的前置步骤。"""
    rec = _ar._run("import_luminaire", {"ies": ies,
                                        "target_pid": int(_ar._ACTIVE.get("dialux_pid") or 0)})
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "ies": d.get("ies"),
            "prototype": d.get("prototype"), "verified": False,
            "note": d.get("note"),
            "state": {"steps": d.get("steps")},
            "evidence": {"inputs": {"ies": ies}}}


def _cmd_place_luminaire_at(*, placements: Any, save: bool = True,
                            evo: Optional[str] = None) -> Dict[str, Any]:
    """真机：按显式坐标逐盏落灯（图纸灯位专用，不经过自动排布）。"""
    if not isinstance(placements, list) or not placements:
        raise ValueError("placements 必须是非空清单，每条 {x,y,z[,rot_z,prototype]}，单位米/度")
    for i, row in enumerate(placements, 1):
        if not isinstance(row, dict):
            raise ValueError(f"第 {i} 条落灯记录不是对象：{type(row).__name__}")
        if row.get("z") is None:
            raise ValueError(f"第 {i} 条落灯记录缺 z（安装高度）。层高不能猜，先确认层高")
    params: Dict[str, Any] = {"placements": placements, "save": bool(save),
                              "target_pid": int(_ar._ACTIVE.get("dialux_pid") or 0)}
    if evo:
        params["evo"] = str(evo)
    rec = _ar._run("place_luminaire_at", params)
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "requested": d.get("requested"),
            "placed": d.get("placed"), "failed": d.get("failed"),
            "already": d.get("already"), "deduped": d.get("deduped", bool(evo)),
            "save": d.get("save"),
            "state": {"requested": d.get("requested"), "placed": d.get("placed"),
                      "already": d.get("already")},
            "evidence": {"inputs": {"count": len(placements), "save": bool(save),
                                    "evo": str(evo) if evo else ""}}}


def _resolve_exclude_map(exclude_ids: Any) -> tuple[str, Dict[str, str]]:
    exclude_source = "caller" if exclude_ids else "platform"
    if exclude_ids:
        if isinstance(exclude_ids, dict):
            return exclude_source, {str(k): str(v) for k, v in exclude_ids.items()}
        return exclude_source, {str(k): "调用方排除" for k in exclude_ids}
    try:
        from optiflow.plan_summary import calc_surface_excludes
        return exclude_source, dict(calc_surface_excludes())
    except Exception as exc:  # noqa: BLE001 - 口径拿不到时明说，不静默全建
        raise RuntimeError(
            f"取不到平台排除口径（optiflow.plan_summary.calc_surface_excludes）：{exc}；"
            "要么装好平台仓，要么显式传 exclude_ids") from exc


def _cmd_calc_surfaces(*, furniture: Any = None, surfaces: Any = None,
                       exclude_ids: Any = None, workplane_m: Optional[float] = None,
                       save: bool = True) -> Dict[str, Any]:
    """真机：每桌一个计算面（IR 家具 bbox → 计算面）。"""
    if surfaces is None:
        if not isinstance(furniture, list) or not furniture:
            raise ValueError("要么给 furniture（IR 家具记录清单），要么给 surfaces（面清单）")
        for i, rec in enumerate(furniture, 1):
            if not isinstance(rec, dict):
                raise ValueError(f"第 {i} 条家具记录不是对象：{type(rec).__name__}")
            bbox = rec.get("bbox")
            if not (isinstance(bbox, (list, tuple)) and len(bbox) == 4):
                raise ValueError(f"第 {i} 条家具记录缺 bbox（需 [x0,y0,x1,y1]）：{rec.get('id')!r}")
    exclude_source, exclude_map = ("caller", {}) if surfaces is not None and not exclude_ids else _resolve_exclude_map(exclude_ids)

    params: Dict[str, Any] = {"save": bool(save),
                              "target_pid": int(_ar._ACTIVE.get("dialux_pid") or 0)}
    if surfaces is not None:
        params["surfaces"] = surfaces
    else:
        params["furniture"] = furniture
        if exclude_map:
            params["exclude_ids"] = exclude_map
    if workplane_m is not None:
        params["workplane_m"] = float(workplane_m)

    rec = _ar._run("calc_surfaces", params)
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "requested": d.get("requested"),
            "created": d.get("created"), "failed": d.get("failed"),
            "skipped": d.get("skipped"), "save": d.get("save"),
            "thin": d.get("thin"), "surfaces": d.get("surfaces"),
            "state": {"requested": d.get("requested"),
                      "created": d.get("created"),
                      "failed": d.get("failed")},
            "evidence": {"inputs": {"furniture": len(furniture or []),
                                    "surfaces": len(surfaces or []),
                                    "exclude_ids": sorted(exclude_map),
                                    "exclude_source": exclude_source,
                                    "workplane_m": workplane_m}}}


def _cmd_calc_points(*, furniture: Any = None, points: Any = None,
                     exclude_ids: Any = None, workplane_m: Optional[float] = None,
                     save: bool = True) -> Dict[str, Any]:
    """真机：小桌面放计算点（只判该点照度，不判 U₀）。"""
    if points is None:
        if not isinstance(furniture, list) or not furniture:
            raise ValueError("要么给 furniture（IR 家具记录清单），要么给 points（点清单）")
        for i, rec in enumerate(furniture, 1):
            if not isinstance(rec, dict):
                raise ValueError(f"第 {i} 条家具记录不是对象：{type(rec).__name__}")
            has_poly = isinstance(rec.get("polygon"), (list, tuple)) and len(rec["polygon"]) >= 3
            bbox = rec.get("bbox")
            has_bbox = isinstance(bbox, (list, tuple)) and len(bbox) == 4
            if not (has_poly or has_bbox):
                raise ValueError(
                    f"第 {i} 条家具记录既无 polygon 也无 bbox，取不出计算点：{rec.get('id')!r}")

    exclude_source, exclude_map = ("caller", {}) if points is not None and not exclude_ids else _resolve_exclude_map(exclude_ids)

    params: Dict[str, Any] = {"save": bool(save),
                              "target_pid": int(_ar._ACTIVE.get("dialux_pid") or 0)}
    if points is not None:
        params["points"] = points
    else:
        params["furniture"] = furniture
        if exclude_map:
            params["exclude_ids"] = exclude_map
    if workplane_m is not None:
        params["workplane_m"] = float(workplane_m)

    rec = _ar._run("calc_points", params)
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "requested": d.get("requested"),
            "created": d.get("created"), "failed": d.get("failed"),
            "skipped": d.get("skipped"), "save": d.get("save"),
            "judged": d.get("judged"), "uniformity": d.get("uniformity"),
            "points": d.get("points"),
            "state": {"requested": d.get("requested"),
                      "created": d.get("created"),
                      "failed": d.get("failed")},
            "evidence": {"inputs": {"furniture": len(furniture or []),
                                    "points": len(points or []),
                                    "exclude_ids": sorted(exclude_map),
                                    "exclude_source": exclude_source,
                                    "workplane_m": workplane_m}}}


def _cmd_place_furniture(*, furniture: Any, save: bool = True) -> Dict[str, Any]:
    if not isinstance(furniture, dict):
        raise RuntimeError("furniture 必须是 IR 家具记录对象（含 id/bbox/height_m）")
    rec = _ar._run("place_furniture", {
        "furniture": furniture,
        "target_pid": int(_ar._ACTIVE.get("dialux_pid") or 0),
        "save": bool(save),
    })
    d = rec.get("data") or {}
    req_tier = str(d.get("requested_tier") or furniture.get("tier") or "Cuboid")
    hit_tier = str(d.get("hit_tier") or req_tier)
    tier_trace = d.get("tier_trace")
    if not isinstance(tier_trace, list):
        tier_trace = [hit_tier]
    return {"steps": d.get("steps"),
            "save": d.get("save"),
            "requested_tier": req_tier,
            "hit_tier": hit_tier,
            "tier_trace": tier_trace,
            "state": {"steps": d.get("steps"), "save": d.get("save"),
                      "requested_tier": req_tier, "hit_tier": hit_tier},
            "evidence": {"inputs": {"furniture_id": furniture.get("id"),
                                    "requested_tier": req_tier,
                                    "save": bool(save)}}}


def _cmd_ugr(*, point: Any = None, step_deg: Optional[float] = None,
             target: Optional[float] = None, ids: Any = None) -> Dict[str, Any]:
    rec = _ar._run("ugr", {"point": point, "step_deg": step_deg,
                           "target": target, "ids": ids})
    d = rec.get("data") or {}
    return {"ugr_max": d.get("ugr_max"), "calc_sec": d.get("calc_sec"),
            "steps": d.get("steps"), "panel_text": d.get("panel_text"),
            "state": {"ugr_max": d.get("ugr_max"), "calc_sec": d.get("calc_sec")},
            "evidence": {"inputs": {"point": point or "复用工程计算点",
                                    "target": target, "ids": ids}}}


def _cmd_export_report(*, pdf: str, ids: Any = None,
                       mode: Optional[str] = None,
                       render_full: Optional[bool] = None) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "pdf": pdf,
        "ids": ids,
        "target_pid": int(_ar._ACTIVE.get("dialux_pid") or 0),
    }
    if mode not in (None, ""):
        params["mode"] = str(mode).strip().lower()
    if render_full is not None:
        params["render_full"] = bool(render_full)
    rec = _ar._run("export_report", params)
    d = rec.get("data") or {}
    return {"pdf": d.get("pdf"), "text_chars": d.get("text_chars"),
            "pages": d.get("pages"), "steps": d.get("steps"),
            "mode": d.get("mode"),
            "state": {"pages": d.get("pages"), "text_chars": d.get("text_chars")},
            "evidence": {"inputs": {"pdf": pdf, "ids": ids,
                                    "mode": mode, "render_full": render_full}}}


def _cmd_send_luminaire(*, luminaire: Any, count_x: Optional[int] = None,
                        count_y: Optional[int] = None,
                        cache_dir: Optional[str] = None) -> Dict[str, Any]:
    """选好的灯具 → 取 IES → 进 DIALux 布灯（复用既有 place_luminaires，不开新 UIA 通道）。"""
    if not isinstance(luminaire, dict):
        raise ValueError(f"灯具记录应为字典（收到 {type(luminaire).__name__}）")
    from optiflow.ies_fetch import ensure_ies

    ies = ensure_ies(luminaire, cache_dir=cache_dir)
    prototype = luminaire.get("luminaire") or luminaire.get("id")
    return _cmd_place_luminaires(ies=str(ies), prototype_name=prototype,
                                 count_x=count_x, count_y=count_y)
