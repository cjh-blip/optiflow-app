# -*- coding: utf-8 -*-
"""进程内 IES 光度评估、DALI 调光求解与多方案对比（从 core.py 拆出）。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from core_ctx import _core


def _resolve_ies_candidate(raw_path: str) -> Path | None:
    """在本地路径、平台仓与打包快照中定位 IES 文件，找不到返回 None。"""
    raw = str(raw_path or "").strip()
    if not raw:
        return None
    p = Path(raw).expanduser()
    if p.is_file():
        return p
    name = p.name
    for cand in (*_core._platform_candidates(), _core.HERE / "optiflow_repo", _core.BUNDLE):
        if not cand:
            continue
        for sub in (cand / "assets" / "ies" / name, cand / "ies" / name):
            if sub.is_file():
                return sub
    return None


def _strip_luminaire_suffix(symbol: str) -> str:
    return re.sub(r"-\d+$", "", str(symbol or "").strip())


def _load_ir_photometry_scene(
    ir_path: str | Path | dict,
    lamp_plan: str | Path | dict | None = None,
    *,
    workplane_m: float = 0.75,
    default_lumens: float = 3000.0,
    default_power_w: float = 30.0,
) -> dict:
    """加载 IR 房间轮廓、过滤后桌面与灯具 IES 光度分布（净高 = 安装 Z - 工作面高度）。"""
    _core._ensure_optiflow_summary()
    from optiflow.algo import IesDistribution, Lambertian, PhotoFixture
    from optiflow.eval_plan import _extract_spaces_and_main, build_eval_plan
    from optiflow.lamp_library import parse_ies_cached

    if isinstance(ir_path, dict):
        ir = ir_path
    else:
        ir = json.loads(Path(ir_path).read_text(encoding="utf-8"))

    plan_dict: dict | None = None
    if isinstance(lamp_plan, dict):
        plan_dict = lamp_plan
    elif lamp_plan:
        lp_p = Path(lamp_plan).expanduser()
        if lp_p.is_file():
            plan_dict = json.loads(lp_p.read_text(encoding="utf-8"))

    by_space_sym_kind: dict[tuple[str, str, str], dict] = {}
    by_sym_kind: dict[tuple[str, str], dict] = {}
    by_sym: dict[str, dict] = {}
    by_kind: dict[str, dict] = {}
    for g in (plan_dict or {}).get("groups") or []:
        if not isinstance(g, dict):
            continue
        sp = str(g.get("space") or "")
        sy = str(g.get("symbol") or "")
        kd = str(g.get("kind") or "")
        if sy:
            by_space_sym_kind[(sp, sy, kd)] = g
            by_sym_kind.setdefault((sy, kd), g)
            by_sym.setdefault(sy, g)
        if kd:
            by_kind.setdefault(kd, g)

    # 单灯微调覆盖表（v0.15.0）：支持按 str(index) / id / symbol 的 dict 或 list[dict]
    raw_ovs = (plan_dict or {}).get("luminaire_overrides")
    ov_by_key: dict[str, dict] = {}
    if isinstance(raw_ovs, dict):
        for k, v in raw_ovs.items():
            if isinstance(v, dict):
                ov_by_key[str(k)] = v
    elif isinstance(raw_ovs, list):
        for v in raw_ovs:
            if not isinstance(v, dict):
                continue
            if v.get("index") is not None:
                ov_by_key[str(v["index"])] = v
            if v.get("id"):
                ov_by_key[str(v["id"])] = v

    _, main = _extract_spaces_and_main(ir)
    room_poly = list(main.get("polygon") or [])
    if len(room_poly) < 3:
        raise ValueError("IR 中缺少有效主房间轮廓 polygon（顶点数 < 3）")
    space_id = str(main.get("id") or main.get("name") or "")
    area_m2 = float(main.get("area_m2") or 0.0)
    room_z = float(main.get("height") or main.get("ceiling_height_m") or main.get("ceil_h") or 3.0)

    ev = build_eval_plan(ir)
    desks = [
        {
            "id": str(s.get("id") or s.get("name") or f"desk-{i + 1}"),
            "x": float(s["x"]),
            "y": float(s["y"]),
            "sx": float(s["sx"]),
            "sy": float(s["sy"]),
            "height_m": float(s.get("z") or workplane_m),
        }
        for i, s in enumerate(ev.get("surfaces") or [])
    ]
    calc_points = list(ev.get("points") or [])

    fixtures: list[PhotoFixture] = []
    lum_meta: list[dict] = []
    ies_sha256s: set[str] = set()
    used_fallback = False

    for idx, lum in enumerate(main.get("luminaires") or []):
        if not isinstance(lum, dict):
            continue
        raw_sym = str(lum.get("symbol") or "")
        sym_base = _strip_luminaire_suffix(raw_sym)
        kind = str(lum.get("kind") or "")
        lum_id = str(lum.get("id") or f"lum-{idx}")
        ov = ov_by_key.get(str(idx)) or ov_by_key.get(lum_id) or {}

        grp = (
            by_space_sym_kind.get((space_id, sym_base, kind))
            or by_sym_kind.get((sym_base, kind))
            or by_sym.get(sym_base)
            or by_kind.get(kind)
        )
        ies_raw = ov.get("ies_path") or (grp or {}).get("ies_path") or lum.get("ies_path") or ""
        ies_p = _resolve_ies_candidate(str(ies_raw))
        if ies_p is not None:
            phot = parse_ies_cached(ies_p)
            dist = IesDistribution(phot)
            pw = float(ov.get("power_w") or phot.input_watts or (grp or {}).get("power_w") or lum.get("power_w") or default_power_w)
            model_name = str(ov.get("model") or (grp or {}).get("model") or (grp or {}).get("sku") or sym_base or ies_p.stem)
            if ov.get("ies_sha256"):
                ies_sha256s.add(str(ov["ies_sha256"]))
            elif (grp or {}).get("ies_sha256"):
                ies_sha256s.add(str(grp["ies_sha256"]))
        else:
            dist = Lambertian(flux=float(lum.get("flux") or lum.get("lumens") or default_lumens))
            pw = float(ov.get("power_w") or (grp or {}).get("power_w") or lum.get("power_w") or default_power_w)
            model_name = str(ov.get("model") or (grp or {}).get("model") or (grp or {}).get("sku") or sym_base or "lambertian-fallback")
            used_fallback = True

        gid = str(ov.get("group_id") or (grp or {}).get("id") or model_name)
        if ov.get("z") is not None:
            z_mount = float(ov["z"])
        else:
            z_mount = float(
                lum["z_override"]
                if lum.get("z_override") is not None
                else (lum["z"] if lum.get("z") is not None else room_z)
            )
        net_h = max(0.2, z_mount - float(workplane_m))
        rot = lum.get("rotation")
        if ov.get("c0_deg") is not None:
            c0_deg = float(ov["c0_deg"]) % 360.0
        elif isinstance(rot, (list, tuple)) and len(rot) >= 3:
            c0_deg = float(rot[2]) % 360.0
        else:
            c0_deg = float(lum.get("c0_deg") or 0.0) % 360.0
        tilt_deg = float(ov.get("tilt_deg") if ov.get("tilt_deg") is not None else (lum.get("tilt_deg") or 0.0))
        role = str(ov.get("role") or lum.get("role") or (grp or {}).get("role") or "general").strip().lower() or "general"
        dim = float(ov["dimming"] if ov.get("dimming") is not None else (lum["dimming"] if lum.get("dimming") is not None else 1.0))
        lx = float(ov["x"] if ov.get("x") is not None else lum["x"])
        ly = float(ov["y"] if ov.get("y") is not None else lum["y"])

        fixtures.append(
            PhotoFixture(
                x=lx,
                y=ly,
                height=net_h,
                distribution=dist,
                c0_deg=c0_deg,
                dimming=dim,
                power_w=pw,
                group_id=gid,
                label=model_name,
                tilt_deg=tilt_deg,
                role=role,
            )
        )
        lum_meta.append(
            {
                "index": idx,
                "id": lum_id,
                "x": lx,
                "y": ly,
                "z": z_mount,
                "c0_deg": c0_deg,
                "tilt_deg": tilt_deg,
                "role": role,
                "model": model_name,
                "group_id": gid,
                "dimming": dim,
                "symbol": raw_sym,
                "overridden": bool(ov),
            }
        )

    return {
        "room_id": space_id,
        "room_polygon": room_poly,
        "area_m2": area_m2,
        "desks": desks,
        "calc_points": calc_points,
        "fixtures": fixtures,
        "lum_meta": lum_meta,
        "ies_sha256s": sorted(ies_sha256s),
        "used_fallback_lambertian": used_fallback,
    }


def evaluate_photometry_from_run(
    ir_path: str | Path | dict,
    *,
    lamp_plan: str | Path | dict | None = None,
    out_dir: str | Path | None = None,
    workplane_m: float = 0.75,
    spacing: float = 0.5,
    margin: float = 0.5,
    maintenance_factor: float = 0.80,
    target_lx: float = 300.0,
    u0_min: float = 0.60,
    occlusion: bool = True,
) -> dict:
    """Task 6.1 进程内 IES 直接照度快速评估 + 预估轨等照度/C0 SVG 渲染。"""
    scene = _load_ir_photometry_scene(ir_path, lamp_plan, workplane_m=workplane_m)
    from optiflow.algo import evaluate_ies_field
    from optiflow.viz import render_c0_orientation_svg, render_isolux_svg

    res = evaluate_ies_field(
        scene["room_polygon"],
        scene["fixtures"],
        area_m2=scene["area_m2"] or None,
        workplane_m=workplane_m,
        spacing=spacing,
        margin=margin,
        maintenance_factor=maintenance_factor,
        desks=scene["desks"] or None,
        target_lx=target_lx,
        u0_min=u0_min,
        occlusion=occlusion,
        return_grid=True,
    )
    grid = res.pop("grid", None)
    isolux_svg = (
        render_isolux_svg(
            scene["room_polygon"],
            grid["xs"],
            grid["ys"],
            grid["values"],
            desks=scene["desks"],
            luminaires=scene["lum_meta"],
            source_track="predicted",
            title="预估工作面等照度分布（仅直接照度）",
        )
        if grid
        else ""
    )
    c0_svg = render_c0_orientation_svg(
        scene["room_polygon"],
        scene["lum_meta"],
        desks=scene["desks"],
        calc_points=scene["calc_points"],
    )

    payload = {
        "ok": True,
        "room_id": scene["room_id"],
        "ies_sha256s": scene["ies_sha256s"],
        "used_fallback_lambertian": scene["used_fallback_lambertian"],
        **res,
    }
    files: dict[str, str] = {}
    if out_dir is not None:
        od = Path(out_dir)
        od.mkdir(parents=True, exist_ok=True)
        p_json = od / "photometry_preview.json"
        p_iso = od / "isolux_predicted.svg"
        p_c0 = od / "c0_orientation.svg"
        p_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if isolux_svg:
            p_iso.write_text(isolux_svg, encoding="utf-8")
            files["isolux_predicted_svg"] = str(p_iso)
        p_c0.write_text(c0_svg, encoding="utf-8")
        files["photometry_preview_json"] = str(p_json)
        files["c0_orientation_svg"] = str(p_c0)

    return {**payload, "files": files}


def optimize_dimming_from_run(
    ir_path: str | Path | dict,
    *,
    lamp_plan: str | Path | dict | None = None,
    out_dir: str | Path | None = None,
    workplane_m: float = 0.75,
    spacing: float = 0.5,
    margin: float = 0.5,
    maintenance_factor: float = 0.80,
    target_lx: float = 500.0,
    target_u0: float = 0.60,
    w_min: float = 0.10,
    w_max: float = 1.00,
    group_by_model: bool = False,
    objective: str = "balanced",
    occlusion: bool = True,
) -> dict:
    """Task 6.1B 基于 A1 响应矩阵的 DALI 调光线性优化 + 调光后热力/C0 图渲染。"""
    scene = _load_ir_photometry_scene(ir_path, lamp_plan, workplane_m=workplane_m)
    from optiflow.algo import PhotoFixture, evaluate_ies_field, optimize_room_dimming
    from optiflow.viz import render_c0_orientation_svg, render_isolux_svg

    field_before = evaluate_ies_field(
        scene["room_polygon"],
        scene["fixtures"],
        area_m2=scene["area_m2"] or None,
        workplane_m=workplane_m,
        spacing=spacing,
        margin=margin,
        maintenance_factor=maintenance_factor,
        desks=None,
        target_lx=target_lx,
        u0_min=target_u0,
        occlusion=occlusion,
        return_grid=True,
    )
    before_grid = (field_before.get("grid") or {}).get("values") or []
    before_vals = [float(v) for row in before_grid for v in row if v is not None]
    scale_vmin = min(before_vals) if before_vals else None
    scale_vmax = max(before_vals) if before_vals else None

    res = optimize_room_dimming(
        scene["room_polygon"],
        scene["fixtures"],
        area_m2=scene["area_m2"] or None,
        workplane_m=workplane_m,
        spacing=spacing,
        margin=margin,
        maintenance_factor=maintenance_factor,
        desks=scene["desks"] or None,
        target_lx=target_lx,
        target_u0=target_u0,
        w_min=w_min,
        w_max=w_max,
        group_by_model=group_by_model,
        objective=objective,
        occlusion=occlusion,
    )
    weights = res.get("weights") or []
    dim_fixtures = [
        PhotoFixture(
            x=f.x,
            y=f.y,
            height=f.height,
            distribution=f.distribution,
            c0_deg=f.c0_deg,
            dimming=float(weights[idx]) if idx < len(weights) else f.dimming,
            power_w=f.power_w,
            group_id=f.group_id,
            label=f.label,
            tilt_deg=float(getattr(f, "tilt_deg", 0.0) or 0.0),
            role=str(getattr(f, "role", "general") or "general"),
        )
        for idx, f in enumerate(scene["fixtures"])
    ]
    dim_meta = [
        {**m, "dimming": float(weights[idx]) if idx < len(weights) else m.get("dimming", 1.0)}
        for idx, m in enumerate(scene["lum_meta"])
    ]
    field_after = evaluate_ies_field(
        scene["room_polygon"],
        dim_fixtures,
        area_m2=scene["area_m2"] or None,
        workplane_m=workplane_m,
        spacing=spacing,
        margin=margin,
        maintenance_factor=maintenance_factor,
        desks=None,
        target_lx=target_lx,
        u0_min=target_u0,
        occlusion=occlusion,
        return_grid=True,
    )
    grid = field_after.get("grid")
    saving_pct = float((res.get("delta") or {}).get("power_saving_pct") or 0.0)
    dim_title = (
        f"DALI 调光后等照度分布（同色标 · 节能 {saving_pct:.1f}%）"
        if saving_pct > 0.05
        else "DALI 调光后等照度分布（满功率 100% · 无下调空间）"
    )
    isolux_dimmed_svg = (
        render_isolux_svg(
            scene["room_polygon"],
            grid["xs"],
            grid["ys"],
            grid["values"],
            desks=scene["desks"],
            luminaires=dim_meta,
            source_track="predicted",
            title=dim_title,
            vmin=scale_vmin,
            vmax=scale_vmax,
        )
        if grid
        else ""
    )
    c0_dimmed_svg = render_c0_orientation_svg(
        scene["room_polygon"],
        dim_meta,
        desks=scene["desks"],
        calc_points=scene["calc_points"],
        title="DALI 调光占比与 C0 朝向分布",
    )

    payload = {
        "room_id": scene["room_id"],
        "area_m2": round(float(scene["area_m2"]), 2) if scene["area_m2"] else None,
        "luminaire_count": len(scene["fixtures"]),
        "ies_sha256s": scene["ies_sha256s"],
        "used_fallback_lambertian": scene["used_fallback_lambertian"],
        **res,
    }
    files: dict[str, str] = {}
    if out_dir is not None:
        od = Path(out_dir)
        od.mkdir(parents=True, exist_ok=True)
        p_json = od / "dimming_plan.json"
        p_iso = od / "isolux_dimmed.svg"
        p_c0 = od / "c0_orientation_dimmed.svg"
        p_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if isolux_dimmed_svg:
            p_iso.write_text(isolux_dimmed_svg, encoding="utf-8")
            files["isolux_dimmed_svg"] = str(p_iso)
        p_c0.write_text(c0_dimmed_svg, encoding="utf-8")
        files["dimming_plan_json"] = str(p_json)
        files["c0_orientation_dimmed_svg"] = str(p_c0)

    return {**payload, "files": files}


def compare_run_variants(
    variants: list[dict],
    *,
    out_html_path: str | Path | None = None,
) -> dict:
    """Task 6.3 多方案并排指标对比与自包含 HTML 片段生成。"""
    _core._ensure_optiflow_summary()
    from optiflow.viz import compare_variants, render_comparison_html

    comp = compare_variants(variants)
    html_snippet = render_comparison_html(comp)
    out: dict = {**comp, "html": html_snippet}
    if out_html_path is not None:
        hp = Path(out_html_path)
        hp.parent.mkdir(parents=True, exist_ok=True)
        hp.write_text(html_snippet, encoding="utf-8")
        out["html_path"] = str(hp)
    return out
