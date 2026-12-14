"""光度领域：照度/调光评估、内部合并、变体对比。"""
from __future__ import annotations

from pathlib import Path
import json
import shutil
from app_ctx import _ap

def _interior_merge(b: dict) -> tuple[int, dict]:
    """Task 2.4：把 interior.json（门窗/分区挂高 Z/表面反射比）合并进本次 run 的 ir.json。"""
    raw_interior = b.get("interior")
    if not raw_interior:
        return 400, _ap._fail("missing_interior", "缺少 interior 参数（JSON 对象或 interior.json 文件路径）")

    if isinstance(raw_interior, dict):
        interior_data = raw_interior
    else:
        p = Path(str(raw_interior)).expanduser()
        if not p.is_file():
            return 400, _ap._fail("missing_interior", f"找不到 interior 文件：{raw_interior}")
        try:
            interior_data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return 400, _ap._fail("invalid_interior", f"interior.json 解析失败：{exc}")
        if not isinstance(interior_data, dict):
            return 400, _ap._fail("invalid_interior", "interior.json 必须是 JSON 对象")

    rid = str(b.get("run_id") or "").strip()
    ir_raw = str(b.get("ir") or b.get("ir_path") or "").strip()
    if not ir_raw and rid:
        cand_ir = _ap._run_artifact_file(rid, "ir.json")
        if cand_ir.is_file():
            ir_raw = str(cand_ir)
    if not ir_raw or not Path(ir_raw).expanduser().is_file():
        return 400, _ap._fail("missing_ir", "缺少 ir 路径（先解析图纸或传 run_id）")

    run_id = _ap._ensure_run(b, kind="interior")
    art_dir = _ap._run_artifact_dir(run_id)
    ir_src = Path(ir_raw).expanduser()
    ir_dest = art_dir / "ir.json"
    base_bak = art_dir / "ir_base.json"
    if not base_bak.is_file():
        shutil.copy2(ir_src, base_bak)

    interior_dest = art_dir / "interior.json"
    interior_dest.write_text(json.dumps(interior_data, ensure_ascii=False, indent=2), encoding="utf-8")

    try:
        merged_res = _ap.core.merge_interior(ir_src, interior_data, out_ir_path=ir_dest)
    except ValueError as exc:
        return 400, _ap._fail("invalid_interior", str(exc), run_id=run_id)

    summary = merged_res["summary"]
    snap = _ap._note_action(
        run_id,
        artifacts=[
            {"key": "interior_json", "path": str(interior_dest),
             "source": "input", "step": "interior"},
            {"key": "ir", "path": str(ir_dest),
             "source": "input", "step": "interior"},
        ],
        details={"interior": summary},
        receipt={
            "action": "interior_merge",
            "ok": True,
            "detail": (f"门窗 {summary['openings']} / 分区 {summary['ceiling_zones']} / "
                       f"挂高 {summary['z_levels']}"),
        },
    )
    return 200, {
        "ok": True,
        "run_id": run_id,
        "manifest_stage": snap["stage"],
        "interior_path": str(interior_dest),
        "ir_path": str(ir_dest),
        "summary": summary,
    }

def _resolve_ir_and_plan(b: dict, *, kind: str) -> tuple[str | None, Path | None, dict | str | Path | None, dict | None]:
    """按参数 / run_id / lamp_plan 三级回退定位 IR 与灯具方案（只读）。"""
    rid = str(b.get("run_id") or "").strip()
    lp_val = b.get("lamp_plan") or b.get("lamp_plan_path")
    if lp_val is None and rid:
        cand_lp = _ap._run_artifact_file(rid, "lamp_plan.json")
        if cand_lp.is_file():
            lp_val = cand_lp

    lp_dict = lp_val if isinstance(lp_val, dict) else None
    if lp_dict is None and isinstance(lp_val, (str, Path)):
        lp_p = Path(str(lp_val)).expanduser()
        if lp_p.is_file():
            lp_dict = _ap._read_json_opt(lp_p)
            lp_val = lp_p

    ir_raw = str(b.get("ir") or b.get("ir_path") or "").strip()
    if not ir_raw and rid:
        cand_ir = _ap._run_artifact_file(rid, "ir.json")
        if cand_ir.is_file():
            ir_raw = str(cand_ir)
    if not ir_raw and isinstance(lp_dict, dict) and lp_dict.get("ir"):
        cand_ir2 = Path(str(lp_dict["ir"])).expanduser()
        if cand_ir2.is_file():
            ir_raw = str(cand_ir2)

    if not ir_raw or not Path(ir_raw).expanduser().is_file():
        return None, None, None, _ap._fail("missing_ir", "缺少 ir 路径（先解析图纸或传 run_id）")

    run_id = _ap._ensure_run(b, kind=kind)
    return run_id, Path(ir_raw).expanduser(), lp_val, None

def _photometry_evaluate(b: dict) -> tuple[int, dict]:
    """Task 6.1：A1 进程内 IES 水平直接照度评估 + 等照度/C0 矢量图落盘。"""
    run_id, ir_path, lp_val, err = _ap._resolve_ir_and_plan(b, kind="photometry")
    if err is not None or run_id is None or ir_path is None:
        return 400, (err or _ap._fail("missing_ir", "缺少 ir 路径"))

    art_dir = _ap._run_artifact_dir(run_id)
    res = _ap.core.evaluate_photometry_from_run(
        ir_path,
        lamp_plan=lp_val,
        out_dir=art_dir,
        workplane_m=float(b.get("workplane_m") or 0.75),
        spacing=float(b.get("spacing") or 0.5),
        margin=float(b.get("margin") or 0.5),
        maintenance_factor=float(b.get("maintenance_factor") or 0.80),
        target_lx=float(b.get("target_lx") or 300.0),
        u0_min=float(b.get("u0_min") or 0.60),
        occlusion=bool(b.get("occlusion", True)),
    )
    files = res.get("files") or {}
    art_refs = []
    urls: dict[str, str] = {}
    for key, fname, fkey in (
        ("photometry_preview", "photometry_preview.json", "photometry_preview_json"),
        ("isolux_predicted_svg", "isolux_predicted.svg", "isolux_predicted_svg"),
        ("c0_orientation_svg", "c0_orientation.svg", "c0_orientation_svg"),
    ):
        fpath = files.get(fkey)
        if fpath and Path(fpath).is_file():
            art_refs.append({"key": key, "path": str(fpath), "source": "estimated", "step": "photometry_eval"})
            urls[key] = f"/file/runs/{run_id}/artifacts/{fname}"

    _ap._note_action(
        run_id,
        artifacts=art_refs,
        details={"photometry_preview": {
            "predicted_avg_lx": res.get("predicted_avg_lx"),
            "predicted_u0": res.get("predicted_u0"),
            "predicted_lpd_w_m2": res.get("predicted_lpd_w_m2"),
            "calibration_status": res.get("calibration_status"),
        }},
        receipt={
            "action": "photometry_evaluate",
            "ok": True,
            "detail": (
                f"预估 {res.get('predicted_avg_lx')} lx · "
                f"U0={res.get('predicted_u0')} · {res.get('elapsed_ms')} ms"
            ),
        },
    )
    return 200, {**res, "run_id": run_id, "urls": urls}

def _photometry_dimming(b: dict) -> tuple[int, dict]:
    """Task 6.1B：基于 A1 响应矩阵的 DALI 调光线性优化 + 调光图落盘。"""
    run_id, ir_path, lp_val, err = _ap._resolve_ir_and_plan(b, kind="dimming")
    if err is not None or run_id is None or ir_path is None:
        return 400, (err or _ap._fail("missing_ir", "缺少 ir 路径"))

    art_dir = _ap._run_artifact_dir(run_id)
    res = _ap.core.optimize_dimming_from_run(
        ir_path,
        lamp_plan=lp_val,
        out_dir=art_dir,
        workplane_m=float(b.get("workplane_m") or 0.75),
        spacing=float(b.get("spacing") or 0.5),
        margin=float(b.get("margin") or 0.5),
        maintenance_factor=float(b.get("maintenance_factor") or 0.80),
        target_lx=float(b.get("target_lx") or 500.0),
        target_u0=float(b.get("target_u0") or 0.60),
        w_min=float(b.get("w_min") or 0.10),
        w_max=float(b.get("w_max") or 1.00),
        group_by_model=bool(b.get("group_by_model", False)),
        objective=str(b.get("objective") or "balanced"),
        occlusion=bool(b.get("occlusion", True)),
    )
    files = res.get("files") or {}
    art_refs = []
    urls: dict[str, str] = {}
    for key, fname, fkey in (
        ("dimming_plan", "dimming_plan.json", "dimming_plan_json"),
        ("isolux_dimmed_svg", "isolux_dimmed.svg", "isolux_dimmed_svg"),
        ("c0_orientation_dimmed_svg", "c0_orientation_dimmed.svg", "c0_orientation_dimmed_svg"),
    ):
        fpath = files.get(fkey)
        if fpath and Path(fpath).is_file():
            art_refs.append({"key": key, "path": str(fpath), "source": "estimated", "step": "photometry_dimming"})
            urls[key] = f"/file/runs/{run_id}/artifacts/{fname}"

    dlt = res.get("delta") or {}
    aft = res.get("after") or {}
    _ap._note_action(
        run_id,
        artifacts=art_refs,
        details={"dimming_plan": {
            "achievable": res.get("achievable"),
            "solve_ms": res.get("solve_ms"),
            "after_avg_lx": aft.get("predicted_avg_lx"),
            "after_u0": aft.get("predicted_u0"),
            "after_lpd_w_m2": aft.get("dimmed_lpd_w_m2"),
            "power_saving_pct": dlt.get("power_saving_pct"),
            "calibration_status": res.get("calibration_status"),
        }},
        receipt={
            "action": "photometry_dimming",
            "ok": True,
            "detail": (
                f"节能 {dlt.get('power_saving_pct')}% · "
                f"调光后 {aft.get('predicted_avg_lx')} lx · {res.get('solve_ms')} ms"
            ),
        },
    )
    return 200, {**res, "run_id": run_id, "urls": urls}

def _variant_from_run_id(rid: str) -> dict | None:
    """从 run 产物中提取对比视图记录（优先实测 report.json，其次 dimming/photometry 预估）。"""
    rep = _ap._read_json_opt(_ap._run_artifact_file(rid, "report.json"))
    if isinstance(rep, dict) and rep.get("avg_lx") is not None:
        return {
            "label": f"{rid} (实测)",
            "source_track": "measured",
            "avg_lx": rep.get("avg_lx"),
            "u0": rep.get("u0"),
            "ugr_max": rep.get("ugr_max") if rep.get("ugr_max") is not None else rep.get("ugr"),
            "installed_lpd_w_m2": rep.get("lpd_w_m2"),
            "installed_power_w": rep.get("power_total_w"),
            "luminaire_count": rep.get("lamp_count"),
        }
    dim = _ap._read_json_opt(_ap._run_artifact_file(rid, "dimming_plan.json"))
    if isinstance(dim, dict) and isinstance(dim.get("after"), dict):
        bef = dim.get("before") or {}
        aft = dim.get("after") or {}
        return {
            "label": f"{rid} (调光预估)",
            "source_track": "predicted",
            "avg_lx": aft.get("predicted_avg_lx"),
            "u0": aft.get("predicted_u0"),
            "installed_lpd_w_m2": bef.get("installed_lpd_w_m2"),
            "dimmed_lpd_w_m2": aft.get("dimmed_lpd_w_m2"),
            "installed_power_w": bef.get("installed_power_w"),
            "dimmed_power_w": aft.get("dimmed_power_w"),
            "luminaire_count": dim.get("luminaire_count"),
            "ies_sha256s": dim.get("ies_sha256s") or [],
        }
    pho = _ap._read_json_opt(_ap._run_artifact_file(rid, "photometry_preview.json"))
    if isinstance(pho, dict) and pho.get("predicted_avg_lx") is not None:
        return {
            "label": f"{rid} (直接照度预估)",
            "source_track": "predicted",
            "avg_lx": pho.get("predicted_avg_lx"),
            "u0": pho.get("predicted_u0"),
            "installed_lpd_w_m2": pho.get("predicted_lpd_w_m2"),
            "dimmed_lpd_w_m2": pho.get("predicted_dimmed_lpd_w_m2"),
            "installed_power_w": pho.get("predicted_installed_power_w"),
            "dimmed_power_w": pho.get("predicted_dimmed_power_w"),
            "luminaire_count": pho.get("luminaire_count"),
            "ies_sha256s": pho.get("ies_sha256s") or [],
        }
    return None

def _compare_variants_http(b: dict) -> tuple[int, dict]:
    """Task 6.3：多方案并排指标对比（支持直接传 variants 或传 run_ids）。"""
    variants = b.get("variants")
    if variants is None and isinstance(b.get("run_ids"), list):
        variants = []
        for raw_rid in b["run_ids"]:
            v = _ap._variant_from_run_id(str(raw_rid).strip())
            if v is not None:
                variants.append(v)

    if not isinstance(variants, list) or len(variants) < 2:
        return 400, _ap._fail("need_two_variants", "至少需要 2 个有效方案（传 variants 或有效 run_ids）")

    rid = str(b.get("run_id") or "").strip()
    out_html = (_ap._run_artifact_dir(rid) / "compare.html") if rid else None
    comp = _ap.core.compare_run_variants(variants, out_html_path=out_html)
    if rid and out_html is not None:
        comp["url"] = f"/file/runs/{rid}/artifacts/compare.html"
    return 200, comp


def _photometry_ugr_svg(b: dict) -> tuple[int, dict]:
    """v0.15.0：渲染逐席位 UGR 棒棒糖图（无 DIALux 观察点实测时诚实输出空态 SVG）。"""
    _ap.core._ensure_optiflow_summary()
    from optiflow.viz import render_ugr_lollipop_svg

    rid = str(b.get("run_id") or "").strip() or None
    limit = float(b.get("limit") or 19.0)
    source_track = str(b.get("source_track") or "measured").strip().lower()
    if source_track not in ("measured", "predicted"):
        source_track = "measured"

    raw_items = b.get("ugr_items")
    items: list[dict] = []
    if isinstance(raw_items, list):
        for i, it in enumerate(raw_items):
            if isinstance(it, dict) and it.get("ugr") is not None:
                items.append({"label": str(it.get("label") or it.get("id") or f"席位 {i + 1}"), "ugr": float(it["ugr"])})
    elif rid:
        rep = _ap._read_json_opt(_ap._run_artifact_file(rid, "report.json"))
        if isinstance(rep, dict):
            pts = rep.get("ugr_points") or rep.get("ugr_items") or []
            if isinstance(pts, list) and pts:
                for i, it in enumerate(pts):
                    if isinstance(it, dict) and it.get("ugr") is not None:
                        items.append({"label": str(it.get("label") or it.get("id") or f"点 {i + 1}"), "ugr": float(it["ugr"])})
            elif rep.get("ugr_max") is not None or rep.get("ugr") is not None:
                val = rep.get("ugr_max") if rep.get("ugr_max") is not None else rep.get("ugr")
                items.append({"label": "UGR_max", "ugr": float(val)})

    svg = render_ugr_lollipop_svg(items, limit=limit, source_track=source_track)
    svg_url = None
    if rid:
        art_dir = _ap._run_artifact_dir(rid)
        svg_p = art_dir / "ugr_lollipop.svg"
        svg_p.write_text(svg, encoding="utf-8")
        svg_url = f"/file/runs/{rid}/artifacts/ugr_lollipop.svg"
    return 200, {
        "ok": True,
        "run_id": rid,
        "measured_count": len(items),
        "limit": limit,
        "source_track": source_track,
        "svg": svg,
        "svg_url": svg_url,
    }
