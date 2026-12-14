# -*- coding: utf-8 -*-
"""元认知双环 HTTP 控制器（承载 `/api/meta/*` 全链路端点，保持 app_http/app_ai <= 800 行）。

设计纪律：
1. 无 LLM 时 100% 离线确定性可跑；所有进程内指标带 ``predicted_`` 前缀。
2. 所有自动推荐、假设建议与自纠偏恒带 ``requires_confirmation=True``，绝不静默覆写已确认产物。
3. 路由均运行在 ``BASE/runs/<run_id>/artifacts/`` 与 ``BASE/memory/``，旧 ``run_id`` 向下兼容。
"""
from __future__ import annotations

import json
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from app_ctx import _ap


def _ensure_plat() -> None:
    _ap.core._ensure_optiflow_summary()


def _parse_query(path: str) -> Dict[str, str]:
    if "?" not in path:
        return {}
    raw_q = path.split("?", 1)[1]
    out: Dict[str, str] = {}
    for k, vals in urllib.parse.parse_qs(raw_q, keep_blank_values=True).items():
        out[k] = vals[0] if vals else ""
    return out


def _read_json(path: Path) -> Optional[dict]:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write_artifact(run_id: str, filename: str, payload: dict) -> Path:
    art_dir = _ap._run_artifact_dir(run_id)
    dest = art_dir / filename
    dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return dest


def _resolve_ir_obj(b: dict, *, kind: str) -> Tuple[Optional[str], Optional[Path], Optional[dict], Optional[dict]]:
    rid = str(b.get("run_id") or "").strip() or None
    if isinstance(b.get("ir"), dict):
        run_id = _ap._ensure_run(b, kind=kind)
        ir_path = _ap._run_artifact_dir(run_id) / "ir.json"
        if not ir_path.is_file():
            ir_path.write_text(json.dumps(b["ir"], ensure_ascii=False, indent=2), encoding="utf-8")
        return run_id, ir_path, b["ir"], None
    run_id, ir_path, _, err = _ap._resolve_ir_and_plan(b, kind=kind)
    if err is not None or run_id is None or ir_path is None:
        return None, None, None, (err or _ap._fail("missing_ir", "缺少 ir 路径（先解析图纸或传 run_id）"))
    ir_obj = _read_json(ir_path)
    if ir_obj is None:
        return None, None, None, _ap._fail("invalid_ir", f"无法读取 IR 文件：{ir_path}")
    return run_id, ir_path, ir_obj, None


def _effective_criteria_dict() -> Dict[str, Any]:
    try:
        rules, src = _ap.criteria_mod.effective(_ap.WORK)
        out: Dict[str, Any] = {
            k: (v.get("value") if isinstance(v, dict) else v)
            for k, v in rules.items()
        }
        out["overridden"] = any(isinstance(v, dict) and v.get("overridden") for v in rules.values())
        out["source"] = src if out["overridden"] else "unconfirmed_default"
        return out
    except Exception:  # noqa: BLE001
        return {}


def meta_assumptions_get(query: Dict[str, str]) -> Tuple[int, dict]:
    """GET /api/meta/assumptions?run_id=... — 读取或现场执行 M1 三态假设审计。"""
    _ensure_plat()
    from optiflow.assumptions import audit_assumptions

    rid = str(query.get("run_id") or "").strip()
    if not rid:
        return 400, _ap._fail("missing_run_id", "缺少 run_id 参数")

    art_dir = _ap._run_artifact_dir(rid)
    cached = _read_json(art_dir / "assumptions.json")
    if cached is not None and query.get("refresh") not in ("1", "true", "yes"):
        return 200, {**cached, "run_id": rid, "cached": True}

    ir_p = _ap._run_artifact_file(rid, "ir.json")
    ir_obj = _read_json(ir_p)
    if ir_obj is None:
        return 400, _ap._fail("missing_ir", f"运行 {rid} 缺少 ir.json")

    ep = _read_json(_ap._run_artifact_file(rid, "eval_plan.json"))
    lp = _read_json(_ap._run_artifact_file(rid, "lamp_plan.json"))
    ctx = _read_json(_ap._run_artifact_file(rid, "interior.json"))
    cal = _read_json(_ap._run_artifact_file(rid, "oracle_calibration.json"))
    res = audit_assumptions(
        ir_obj,
        eval_plan=ep,
        lamp_plan=lp,
        interior_context=ctx,
        criteria=_effective_criteria_dict(),
        calibration_report=cal,
        user_hint=str(query.get("hint") or ""),
    )
    res["run_id"] = rid
    _write_artifact(rid, "assumptions.json", res)
    return 200, res


def meta_assumptions_post(b: dict) -> Tuple[int, dict]:
    """POST /api/meta/assumptions — 审计并应用用户确认假设，落盘 artifacts/assumptions.json。"""
    _ensure_plat()
    from optiflow.assumptions import apply_assumption_overrides, audit_assumptions

    run_id, ir_path, ir_obj, err = _resolve_ir_obj(b, kind="meta_assumptions")
    if err is not None or run_id is None or ir_obj is None:
        return 400, (err or _ap._fail("missing_ir", "缺少 ir"))

    ep = b.get("eval_plan") if isinstance(b.get("eval_plan"), dict) else _read_json(_ap._run_artifact_file(run_id, "eval_plan.json"))
    lp = b.get("lamp_plan") if isinstance(b.get("lamp_plan"), dict) else _read_json(_ap._run_artifact_file(run_id, "lamp_plan.json"))
    ctx = b.get("interior_context") if isinstance(b.get("interior_context"), dict) else _read_json(_ap._run_artifact_file(run_id, "interior.json"))
    overrides = b.get("overrides") if isinstance(b.get("overrides"), dict) else None
    crit = b.get("criteria") if isinstance(b.get("criteria"), dict) else _effective_criteria_dict()

    res = audit_assumptions(
        ir_obj,
        eval_plan=ep,
        lamp_plan=lp,
        interior_context=ctx,
        criteria=crit,
        user_overrides=overrides,
        user_hint=str(b.get("hint") or b.get("user_hint") or ""),
    )
    if overrides:
        res = apply_assumption_overrides(res, overrides)
    res["run_id"] = run_id
    dest = _write_artifact(run_id, "assumptions.json", res)
    _ap._note_action(
        run_id,
        artifacts=[{"key": "assumptions", "path": str(dest), "source": "estimated", "step": "meta_assumptions"}],
        details={"assumptions_summary": res["summary"]},
        receipt={
            "action": "meta_assumptions",
            "ok": True,
            "detail": f"known={res['summary']['known_from_source']} assumed={res['summary']['assumed_with_default']} must_ask={res['summary']['must_ask']}",
        },
    )
    return 200, {**res, "artifact_path": str(dest)}


def meta_what_if_post(b: dict) -> Tuple[int, dict]:
    """POST /api/meta/what_if — M4 4 维 What-If 敏感性扫描 + 淘汰账本，落盘 sensitivity_report.json。"""
    _ensure_plat()
    from optiflow.sensitivity import build_rejection_ledger, run_what_if_sensitivity

    run_id, ir_path, lp_val, err = _ap._resolve_ir_and_plan(b, kind="meta_what_if")
    if err is not None or run_id is None or ir_path is None:
        return 400, (err or _ap._fail("missing_ir", "缺少 ir 路径"))

    workplane_m = float(b.get("workplane_m") or 0.75)
    scene = _ap.core._load_ir_photometry_scene(ir_path, lp_val, workplane_m=workplane_m)
    mount_h = float(b.get("mount_height_m") or (scene["lum_meta"][0]["z"] if scene["lum_meta"] else 3.0))
    mf = float(b.get("maintenance_factor") or 0.80)
    target_lx = float(b.get("target_lx") or 300.0)
    target_u0 = float(b.get("target_u0") or 0.60)
    lpd_limit = float(b.get("lpd_limit") or 8.0)

    sens = run_what_if_sensitivity(
        scene["room_polygon"],
        scene["fixtures"],
        area_m2=scene["area_m2"] or None,
        mount_height_m=mount_h,
        workplane_m=workplane_m,
        maintenance_factor=mf,
        target_lx=target_lx,
        target_u0=target_u0,
        lpd_limit=lpd_limit,
        spacing=float(b.get("spacing") or 0.65),
        margin=float(b.get("margin") or 0.50),
        occlusion=bool(b.get("occlusion", True)),
    )
    cands = b.get("candidates")
    if isinstance(cands, list) and cands:
        sens["rejection_ledger"] = build_rejection_ledger(
            cands,
            selected_id=b.get("selected_id"),
            target_lx=target_lx,
            target_u0=target_u0,
            lpd_limit=lpd_limit,
        )
    sens["run_id"] = run_id
    dest = _write_artifact(run_id, "sensitivity_report.json", sens)
    _ap._note_action(
        run_id,
        artifacts=[{"key": "sensitivity_report", "path": str(dest), "source": "estimated", "step": "meta_what_if"}],
        details={"sensitivity_elapsed_ms": sens["elapsed_ms"]},
        receipt={
            "action": "meta_what_if",
            "ok": True,
            "detail": f"4维敏感性扫描完成（{sens['elapsed_ms']} ms）",
        },
    )
    return 200, {**sens, "artifact_path": str(dest)}


def meta_explain_get(
    query: Dict[str, str],
    *,
    llm_callable: Optional[Callable[[Dict[str, Any]], str]] = None,
) -> Tuple[int, dict]:
    """GET /api/meta/explain?run_id=... — 生成经过防篡改校核闸验证的可解释设计说明。"""
    _ensure_plat()
    from optiflow.sensitivity import generate_design_explanation

    rid = str(query.get("run_id") or "").strip()
    if not rid:
        return 400, _ap._fail("missing_run_id", "缺少 run_id 参数")

    assump = _read_json(_ap._run_artifact_file(rid, "assumptions.json"))
    sens = _read_json(_ap._run_artifact_file(rid, "sensitivity_report.json"))
    gates = _read_json(_ap._run_artifact_file(rid, "decision_gates.json"))
    rep = _read_json(_ap._run_artifact_file(rid, "report.json"))
    if assump is None and sens is None:
        # 向下兼容旧 run_id：若尚无新产物，现场跑一次只读假设审计
        ir_p = _ap._run_artifact_file(rid, "ir.json")
        if not ir_p.is_file():
            return 400, _ap._fail("missing_meta_context", f"运行 {rid} 尚无假设或敏感性产物")
        _, assump = meta_assumptions_get({"run_id": rid})

    truth = {
        "run_id": rid,
        "assumptions": assump or {},
        "sensitivity_report": sens or {},
        "rejection_ledger": (sens or {}).get("rejection_ledger") or {},
        "decision_gates": gates or {},
        "measured_report": rep or {},
    }
    ai_cfg_path = Path(_ap.BASE) / "ai_config.json"
    llm_cfg = _read_json(ai_cfg_path) or {}
    explained = generate_design_explanation(truth, llm_config=llm_cfg, llm_callable=llm_callable)
    return 200, {**explained, "run_id": rid}


def meta_strategy_post(b: dict) -> Tuple[int, dict]:
    """POST /api/meta/strategy — M2 四套策略画像与 Tier 0->1->2 算力路由调度。"""
    _ensure_plat()
    from optiflow.meta_strategy import run_compute_tier_router

    run_id, ir_path, ir_obj, err = _resolve_ir_obj(b, kind="meta_strategy")
    if err is not None or run_id is None or ir_path is None:
        return 400, (err or _ap._fail("missing_ir", "缺少 ir 路径"))

    lp_val = b.get("lamp_plan") or b.get("lamp_plan_path")
    if lp_val is None:
        cand_lp = _ap._run_artifact_file(run_id, "lamp_plan.json")
        if cand_lp.is_file():
            lp_val = cand_lp

    workplane_m = float(b.get("workplane_m") or 0.75)
    scene = _ap.core._load_ir_photometry_scene(ir_path, lp_val, workplane_m=workplane_m)
    mount_h = float(b.get("mount_height_m") or (scene["lum_meta"][0]["z"] if scene["lum_meta"] else 3.0))
    strategy_id = str(b.get("strategy_id") or "general_office").strip()
    lib_entries = b.get("library_entries") if isinstance(b.get("library_entries"), list) else None
    lamp_positions = b.get("lamp_positions") if isinstance(b.get("lamp_positions"), list) else None
    if lamp_positions is None and lib_entries is not None:
        lamp_positions = [
            {
                "x": m["x"],
                "y": m["y"],
                "z": m["z"],
                "c0_deg": m["c0_deg"],
                "tilt_deg": m.get("tilt_deg", 0.0),
                "role": m.get("role", "general"),
            }
            for m in (scene.get("lum_meta") or [])
        ]

    res = run_compute_tier_router(
        scene["room_polygon"],
        scene["fixtures"],
        strategy_id=strategy_id,
        ir=ir_obj,
        user_hint=str(b.get("hint") or b.get("user_hint") or ""),
        area_m2=scene["area_m2"] or None,
        mount_height_m=mount_h,
        workplane_m=workplane_m,
        target_lx=float(b.get("target_lx") or 300.0),
        target_u0=float(b.get("target_u0") or 0.60),
        lpd_limit=float(b.get("lpd_limit") or 8.0),
        spacing=float(b.get("spacing") or 0.65),
        margin=float(b.get("margin") or 0.50),
        occlusion=bool(b.get("occlusion", True)),
        enable_tilt_opt=bool(b.get("enable_tilt_opt", False)),
        desks=scene.get("desks") or None,
        library_entries=lib_entries,
        lamp_positions=lamp_positions,
        wall_target_ratio=float(b.get("wall_target_ratio") or 0.35),
    )
    res["run_id"] = run_id
    dest = _write_artifact(run_id, "strategy_profile.json", res)
    _ap._note_action(
        run_id,
        artifacts=[{"key": "strategy_profile", "path": str(dest), "source": "estimated", "step": "meta_strategy"}],
        details={
            "strategy_id": res["profile"]["id"],
            "recommended_candidate_id": res.get("recommended_candidate_id"),
            "timings_ms": res.get("timings_ms"),
        },
        receipt={
            "action": "meta_strategy",
            "ok": True,
            "detail": f"策略 {res['profile']['id']} -> 推荐 {res.get('recommended_candidate_id')}（Tier1 {res['timings_ms']['tier1_ms']} ms）",
        },
    )
    return 200, {**res, "artifact_path": str(dest)}


def meta_diagnose_post(b: dict) -> Tuple[int, dict]:
    """POST /api/meta/diagnose — M3a 6 类确定性物理归因诊断。"""
    _ensure_plat()
    from optiflow.physics_diagnoser import diagnose_lighting_physics

    run_id, ir_path, _, err = _resolve_ir_obj(b, kind="meta_diagnose")
    if err is not None or run_id is None or ir_path is None:
        return 400, (err or _ap._fail("missing_ir", "缺少 ir 路径"))

    lp_val = b.get("lamp_plan") or b.get("lamp_plan_path")
    if lp_val is None:
        cand_lp = _ap._run_artifact_file(run_id, "lamp_plan.json")
        if cand_lp.is_file():
            lp_val = cand_lp

    workplane_m = float(b.get("workplane_m") or 0.75)
    scene = _ap.core._load_ir_photometry_scene(ir_path, lp_val, workplane_m=workplane_m)
    measured = b.get("measured") if isinstance(b.get("measured"), dict) else _read_json(_ap._run_artifact_file(run_id, "report.json"))
    res = diagnose_lighting_physics(
        scene["room_polygon"],
        scene["fixtures"],
        area_m2=scene["area_m2"] or None,
        target_lx=float(b.get("target_lx") or 300.0),
        target_u0=float(b.get("target_u0") or 0.60),
        lpd_limit=float(b.get("lpd_limit") or 8.0),
        maintenance_factor=float(b.get("maintenance_factor") or 0.80),
        spacing=float(b.get("spacing") or 0.55),
        margin=float(b.get("margin") or 0.50),
        measured=measured,
        occlusion=bool(b.get("occlusion", True)),
    )
    res["run_id"] = run_id
    dest = _write_artifact(run_id, "diagnosis_report.json", res)
    _ap._note_action(
        run_id,
        artifacts=[{"key": "diagnosis_report", "path": str(dest), "source": "estimated", "step": "meta_diagnose"}],
        details={"fault_codes": res["fault_codes"], "compliant_predicted": res["compliant_predicted"]},
        receipt={
            "action": "meta_diagnose",
            "ok": True,
            "detail": f"故障码 {res['fault_codes'] or ['none']} · 预估 Ē={res['metrics']['predicted_avg_lx']} lx",
        },
    )
    return 200, {**res, "artifact_path": str(dest)}


def meta_self_correct_post(b: dict) -> Tuple[int, dict]:
    """POST /api/meta/self_correct — M3b MAX_ROUNDS=3 有界自纠偏状态机，落盘 diagnosis_trace.json。"""
    _ensure_plat()
    from optiflow.self_correct import run_bounded_self_correction

    run_id, ir_path, _, err = _resolve_ir_obj(b, kind="meta_self_correct")
    if err is not None or run_id is None or ir_path is None:
        return 400, (err or _ap._fail("missing_ir", "缺少 ir 路径"))

    lp_val = b.get("lamp_plan") or b.get("lamp_plan_path")
    if lp_val is None:
        cand_lp = _ap._run_artifact_file(run_id, "lamp_plan.json")
        if cand_lp.is_file():
            lp_val = cand_lp

    workplane_m = float(b.get("workplane_m") or 0.75)
    scene = _ap.core._load_ir_photometry_scene(ir_path, lp_val, workplane_m=workplane_m)
    measured = b.get("measured") if isinstance(b.get("measured"), dict) else _read_json(_ap._run_artifact_file(run_id, "report.json"))
    res = run_bounded_self_correction(
        scene["room_polygon"],
        scene["fixtures"],
        area_m2=scene["area_m2"] or None,
        strategy_id=str(b.get("strategy_id") or "general_office"),
        target_lx=float(b.get("target_lx") or 300.0),
        target_u0=float(b.get("target_u0") or 0.60),
        lpd_limit=float(b.get("lpd_limit") or 8.0),
        maintenance_factor=float(b.get("maintenance_factor") or 0.80),
        spacing=float(b.get("spacing") or 0.60),
        margin=float(b.get("margin") or 0.50),
        measured=measured,
        occlusion=bool(b.get("occlusion", True)),
    )
    res["run_id"] = run_id
    dest = _write_artifact(run_id, "diagnosis_trace.json", res)
    _ap._note_action(
        run_id,
        artifacts=[{"key": "diagnosis_trace", "path": str(dest), "source": "estimated", "step": "meta_self_correct"}],
        details={
            "self_correct_status": res["status"],
            "rounds_executed": res["rounds_executed"],
            "escalated_to_l2": res["escalated_to_l2"],
        },
        receipt={
            "action": "meta_self_correct",
            "ok": True,
            "detail": f"{res['status']} · {res['rounds_executed']}/{res['max_rounds']} 轮 · L2={res['escalated_to_l2']}",
        },
    )
    return 200, {**res, "artifact_path": str(dest)}


def meta_lessons_get(query: Dict[str, str]) -> Tuple[int, dict]:
    """GET /api/meta/lessons — 查询 BASE/memory/lessons_ledger.json（仅作软提示）。"""
    _ensure_plat()
    from optiflow.lessons_memory import query_lessons

    res = query_lessons(
        _ap.BASE,
        room_type=str(query.get("room_type") or ""),
        lamp_model=str(query.get("lamp_model") or ""),
        ies_sha256=str(query.get("ies_sha256") or ""),
        ceiling_type=str(query.get("ceiling_type") or ""),
        category=str(query.get("category") or ""),
        include_ignored=str(query.get("include_ignored") or "").lower() in ("1", "true", "yes"),
    )
    return 200, res


def meta_lessons_post(b: dict) -> Tuple[int, dict]:
    """POST /api/meta/lessons — 增/改/置顶/忽略/删除跨项目经验条目。"""
    _ensure_plat()
    from optiflow.lessons_memory import add_lesson, delete_lesson, update_lesson

    action = str(b.get("action") or "add").strip().lower()
    if action in ("add", "create"):
        try:
            res = add_lesson(
                _ap.BASE,
                category=str(b.get("category") or "user_preference"),
                title=str(b.get("title") or ""),
                content=str(b.get("content") or ""),
                tags=b.get("tags") if isinstance(b.get("tags"), dict) else None,
                source_run_id=str(b.get("run_id") or b.get("source_run_id") or ""),
                pinned=bool(b.get("pinned", False)),
            )
            return 200, res
        except ValueError as exc:
            return 400, _ap._fail("bad_lesson", str(exc))

    lid = str(b.get("id") or "").strip()
    if not lid:
        return 400, _ap._fail("missing_lesson_id", "缺少经验条目 id")

    if action == "delete":
        try:
            return 200, delete_lesson(_ap.BASE, lid)
        except KeyError as exc:
            return 404, _ap._fail("not_found", str(exc))

    if action in ("update", "pin", "ignore"):
        pinned = True if action == "pin" else b.get("pinned")
        ignored = True if action == "ignore" else b.get("ignored")
        try:
            res = update_lesson(
                _ap.BASE,
                lid,
                pinned=bool(pinned) if pinned is not None else None,
                ignored=bool(ignored) if ignored is not None else None,
                title=b.get("title"),
                content=b.get("content"),
                tags=b.get("tags") if isinstance(b.get("tags"), dict) else None,
            )
            return 200, res
        except KeyError as exc:
            return 404, _ap._fail("not_found", str(exc))

    return 400, _ap._fail("bad_action", f"不支持的 action：{action}")


def meta_lessons_delete(query: Dict[str, str], b: Optional[dict] = None) -> Tuple[int, dict]:
    """DELETE /api/meta/lessons — 删除指定经验条目。"""
    _ensure_plat()
    from optiflow.lessons_memory import delete_lesson

    lid = str(query.get("id") or (b or {}).get("id") or "").strip()
    if not lid:
        return 400, _ap._fail("missing_lesson_id", "缺少经验条目 id")
    try:
        return 200, delete_lesson(_ap.BASE, lid)
    except KeyError as exc:
        return 404, _ap._fail("not_found", str(exc))


def _has_dialux_measured(run_id: str) -> Tuple[bool, Optional[dict]]:
    rep = _read_json(_ap._run_artifact_file(run_id, "report.json"))
    if isinstance(rep, dict):
        vals = rep.get("values") if isinstance(rep.get("values"), dict) else rep
        if vals.get("avg_lx") is not None or (vals.get("surfaces") or []):
            return True, rep
    try:
        man = _ap._workflow().status(run_id)
        for a in (man.get("artifacts") or []):
            if isinstance(a, dict) and a.get("source") == "dialux_report":
                return True, rep
        if ((man.get("details") or {}).get("real_results") or {}).get("values"):
            return True, rep
    except Exception:  # noqa: BLE001
        pass
    return False, rep


def meta_gates_get(query: Dict[str, str]) -> Tuple[int, dict]:
    """GET /api/meta/gates?run_id=... — 读取或初始化三道决策门状态（兼容旧 run_id）。"""
    rid = str(query.get("run_id") or "").strip()
    if not rid:
        return 400, _ap._fail("missing_run_id", "缺少 run_id 参数")
    gates_p = _ap._run_artifact_file(rid, "decision_gates.json")
    data = _read_json(gates_p) or {"schema_version": "1.0", "run_id": rid, "gates": {}}
    has_meas, _ = _has_dialux_measured(rid)
    return 200, {
        "ok": True,
        "run_id": rid,
        "has_dialux_measured": has_meas,
        **data,
    }


def meta_gate_decide_post(b: dict) -> Tuple[int, dict]:
    """POST /api/meta/gate_decide — 记录 Gate 1/2/3 人类决策，落盘 decision_gates.json。"""
    _ensure_plat()
    rid = str(b.get("run_id") or "").strip()
    if not rid:
        return 400, _ap._fail("missing_run_id", "缺少 run_id 参数")

    gate = str(b.get("gate") or "").strip().lower()
    if gate not in ("gate1", "gate2", "gate3"):
        return 400, _ap._fail("bad_gate", f"未知决策门 {gate!r}，只认 gate1 / gate2 / gate3")

    decision = str(b.get("decision") or "confirmed").strip()
    has_meas, _ = _has_dialux_measured(rid)
    compliance_verified = False

    if gate == "gate3":
        if decision in ("compliance_verified", "approved", "sign_off", "pass"):
            if not has_meas:
                return 400, {
                    **_ap._fail(
                        "missing_dialux_measured",
                        "Gate 3 终审拦截：缺少 DIALux 实测报告 PDF/读数，禁止签发「规范已复核通过」；仅允许按 draft_unverified_only 存档。",
                    ),
                    "run_id": rid,
                    "gate": "gate3",
                    "compliance_verified": False,
                    "has_dialux_measured": False,
                }
            compliance_verified = True
        elif decision == "draft_unverified_only":
            compliance_verified = False
        else:
            compliance_verified = bool(has_meas and b.get("compliance_verified", False))

    gates_p = _ap._run_artifact_file(rid, "decision_gates.json")
    doc = _read_json(gates_p) or {"schema_version": "1.0", "run_id": rid, "gates": {}}
    gates = dict(doc.get("gates") or {})
    entry: Dict[str, Any] = {
        "gate": gate,
        "decision": decision,
        "decided_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "note": str(b.get("note") or "").strip(),
        "payload": b.get("payload") if isinstance(b.get("payload"), dict) else {},
    }
    if gate == "gate3":
        entry["compliance_verified"] = compliance_verified
        entry["has_dialux_measured"] = has_meas
    gates[gate] = entry
    doc["gates"] = gates
    doc["run_id"] = rid
    doc["updated_at"] = entry["decided_at"]

    dest = _write_artifact(rid, "decision_gates.json", doc)

    recorded_lesson = None
    rec_raw = b.get("record_lesson")
    if isinstance(rec_raw, dict) and str(rec_raw.get("title") or "").strip() and str(rec_raw.get("content") or "").strip():
        from optiflow.lessons_memory import add_lesson

        recorded_lesson = add_lesson(
            _ap.BASE,
            category=str(rec_raw.get("category") or "user_preference"),
            title=str(rec_raw["title"]),
            content=str(rec_raw["content"]),
            tags=rec_raw.get("tags") if isinstance(rec_raw.get("tags"), dict) else None,
            source_run_id=rid,
        )

    _ap._note_action(
        rid,
        artifacts=[{"key": "decision_gates", "path": str(dest), "source": "other", "step": gate}],
        details={f"{gate}_decision": decision, "compliance_verified": compliance_verified if gate == "gate3" else None},
        receipt={
            "action": f"meta_{gate}",
            "ok": True,
            "detail": f"{gate} 决策：{decision}" + ("（未实测仅存档）" if gate == "gate3" and not compliance_verified else ""),
        },
    )
    return 200, {
        "ok": True,
        "run_id": rid,
        "gate": gate,
        "decision": decision,
        "compliance_verified": compliance_verified,
        "has_dialux_measured": has_meas,
        "artifact_path": str(dest),
        "gates": gates,
        **({"recorded_lesson": recorded_lesson} if recorded_lesson else {}),
    }


def meta_scene3d_get(query: Dict[str, str]) -> Tuple[int, dict]:
    """GET /api/meta/scene3d?run_id=... — 返回纯前端 2.5D/3D 轴测预览所需空间、吊顶、门窗、灯具倾角与热力图数据。"""
    _ensure_plat()
    from optiflow.algo.photometry_eval import CALIBRATION_STATUS, evaluate_ies_field
    from optiflow.eval_plan import _extract_spaces_and_main

    rid = str(query.get("run_id") or "").strip()
    if not rid:
        return 400, _ap._fail("missing_run_id", "缺少 run_id 参数")

    ir_p = _ap._run_artifact_file(rid, "ir.json")
    ir_obj = _read_json(ir_p)
    if ir_obj is None:
        return 400, _ap._fail("missing_ir", f"运行 {rid} 缺少 ir.json")

    lp_obj = _read_json(_ap._run_artifact_file(rid, "lamp_plan.json"))
    ctx_obj = _read_json(_ap._run_artifact_file(rid, "interior.json")) or {}
    _, main = _extract_spaces_and_main(ir_obj)
    workplane_m = float(query.get("workplane_m") or 0.75)
    scene = _ap.core._load_ir_photometry_scene(ir_obj, lp_obj, workplane_m=workplane_m)

    ceil_h = float(
        main.get("ceil_h")
        or main.get("ceiling_height_m")
        or main.get("height")
        or ctx_obj.get("ceil_h")
        or 3.0
    )
    ceiling_zones = list(main.get("ceiling_zones") or ctx_obj.get("ceiling_zones") or [])
    openings = list(main.get("openings") or ctx_obj.get("openings") or [])

    furniture: list[dict] = []
    for i, item in enumerate(main.get("furniture") or scene.get("desks") or []):
        if not isinstance(item, dict):
            continue
        rec = dict(item)
        rec.setdefault("id", str(rec.get("name") or f"furn-{i + 1}"))
        rec.setdefault("height_m", float(rec.get("height_m") or rec.get("z") or workplane_m))
        furniture.append(rec)

    heatmap = None
    if scene["fixtures"]:
        ev = evaluate_ies_field(
            scene["room_polygon"],
            scene["fixtures"],
            area_m2=scene["area_m2"] or None,
            workplane_m=workplane_m,
            spacing=0.65,
            margin=0.35,
            return_grid=True,
        )
        grid = ev.get("grid") or {}
        vals = [float(v) for row in (grid.get("values") or []) for v in row if v is not None]
        heatmap = {
            "xs": grid.get("xs") or [],
            "ys": grid.get("ys") or [],
            "values": grid.get("values") or [],
            "vmin": min(vals) if vals else 0.0,
            "vmax": max(vals) if vals else 1.0,
            "predicted_avg_lx": ev.get("predicted_avg_lx"),
            "predicted_u0": ev.get("predicted_u0"),
            "source_track": "predicted",
            "calibration_status": CALIBRATION_STATUS,
        }

    return 200, {
        "ok": True,
        "run_id": rid,
        "room_id": scene["room_id"],
        "room_polygon": scene["room_polygon"],
        "area_m2": scene["area_m2"],
        "ceiling_height_m": ceil_h,
        "workplane_m": workplane_m,
        "ceiling_zones": ceiling_zones,
        "openings": openings,
        "furniture": furniture,
        "luminaires": scene["lum_meta"],
        "heatmap": heatmap,
        "source_track": "predicted",
        "calibration_status": CALIBRATION_STATUS,
    }
