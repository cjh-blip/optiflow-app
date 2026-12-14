"""场景智能分流与家具自动装填领域模块（v0.13.0）。

1. `.evo` 快检分流：已有家具则跳过家具生成；有房间无家具则仅补装家具；无房间无家具则 STF 建房 + 批量装填；
2. 家具匹配预览（`POST /api/furniture/match`）：结合 494 条外置目录给出类别与合理高度；
3. 真机自动建房装家具（`POST /api/real/setup_scene`）：异步 job，逐件调 `dialux.real.place_furniture` 并拆包复核。
"""
from __future__ import annotations

import json
from pathlib import Path
from app_ctx import _ap


def _scene_routing_from_evo(evo_info: dict) -> dict:
    """根据 `.evo` 快检结果给出明确的场景分流建议。"""
    if not isinstance(evo_info, dict) or not evo_info.get("ok"):
        return {
            "mode": "unknown",
            "skip_furniture": False,
            "furniture_count": 0,
            "has_furniture": False,
            "has_room": False,
            "message": str((evo_info or {}).get("error") or "无法读取 .evo 工程"),
        }
    furn_n = int(evo_info.get("furniture_count") or 0)
    room_n = int(evo_info.get("space_count") or 0)
    lum_n = int(evo_info.get("luminaire_count") or 0)
    has_furn = bool(evo_info.get("has_furniture") or furn_n > 0)
    has_room = bool(evo_info.get("has_room") or room_n > 0)

    if has_furn:
        return {
            "mode": "reuse_evo_with_furniture",
            "skip_furniture": True,
            "furniture_count": furn_n,
            "has_furniture": True,
            "has_room": has_room,
            "message": f"已检测到 {furn_n} 件家具（{room_n} 间房 · {lum_n} 盏灯），将自动跳过家具生成，直接选灯/换型",
        }
    if has_room:
        return {
            "mode": "reuse_evo_empty_furniture",
            "skip_furniture": False,
            "furniture_count": 0,
            "has_furniture": False,
            "has_room": True,
            "message": f"检测到现成房间（{room_n} 间房）但无家具（0 件），可根据图纸自动装填家具",
        }
    return {
        "mode": "build_from_stf",
        "skip_furniture": False,
        "furniture_count": 0,
        "has_furniture": False,
        "has_room": False,
        "message": "未检测到现成房间与家具，将通过 STF 建房并按家具库自动装填",
    }


def _resolve_ir_file(b: dict) -> tuple[str | None, Path | None, dict | None]:
    rid = str(b.get("run_id") or "").strip() or None
    ir_raw = str(b.get("ir") or b.get("ir_path") or "").strip()
    if not ir_raw and rid:
        cand = _ap._run_artifact_file(rid, "ir.json")
        if cand.is_file():
            ir_raw = str(cand)
    if not ir_raw or not Path(ir_raw).expanduser().is_file():
        return rid, None, _ap._fail("missing_ir", "还没有解析结果（ir.json）：先解析图纸或传 run_id")
    return rid, Path(ir_raw).expanduser(), None


def _furniture_match(b: dict) -> tuple[int, dict]:
    """POST /api/furniture/match：匹配 IR 家具到 DIALux 家具库类别与高度。"""
    _, ir_path, err = _resolve_ir_file(b)
    if err is not None or ir_path is None:
        return 400, (err or _ap._fail("missing_ir", "缺少 ir 路径"))

    run_id = _ap._ensure_run(b, kind="furniture_match")
    art_dir = _ap._run_artifact_dir(run_id)
    out_json = art_dir / "furniture_plan.json"
    res = _ap.core.plan_furniture_from_ir(
        ir_path,
        out_json=out_json,
        catalog_path=b.get("catalog_path"),
    )
    if not res.get("ok"):
        return 400, _ap._fail(str(res.get("code") or "furniture_match_failed"),
                               str(res.get("error") or "家具匹配失败"), run_id=run_id)

    _ap._note_action(
        run_id,
        artifacts=[{"key": "furniture_plan", "path": str(out_json), "source": "input", "step": "furniture_match"}],
        details={"furniture_match": {
            "count": res.get("count", 0),
            "by_category": res.get("by_category") or {},
            "catalog_source": res.get("catalog_source"),
            "catalog_sha256": res.get("catalog_sha256"),
        }},
        receipt={
            "action": "furniture_match",
            "ok": True,
            "detail": f"匹配 {res.get('count', 0)} 件家具（来源 {res.get('catalog_source')}）",
        },
    )
    return 200, {**res, "run_id": run_id, "plan_path": str(out_json)}


def _setup_scene(
    run_id: str | None,
    *,
    evo: str | None = None,
    ir_path: str | None = None,
    catalog_path: str | None = None,
    force_furniture: bool = False,
) -> dict:
    """场景智能分流执行：含家具 .evo 跳过重建；否则 STF 建房 + FurnitureBatch 逐件装填。"""
    evo_str = str(evo or "").strip() or (_ap._project_evo(run_id) if run_id else None)
    evo_info = _ap.core.inspect_evo_fast(evo_str) if evo_str and Path(evo_str).expanduser().is_file() else None
    routing = _scene_routing_from_evo(evo_info) if evo_info else {
        "mode": "build_from_stf", "skip_furniture": False, "furniture_count": 0,
        "has_furniture": False, "has_room": False, "message": "未提供现成 .evo，将通过 STF 建房并自动装填家具",
    }

    if routing["skip_furniture"] and not force_furniture:
        return {
            "ok": True,
            "mode": routing["mode"],
            "skipped_furniture": True,
            "imported_stf": False,
            "furniture_count": routing["furniture_count"],
            "furniture_planned": 0,
            "furniture_placed": 0,
            "furniture_failed": 0,
            "evo": evo_str,
            "message": routing["message"],
        }

    _, ir_p, err = _resolve_ir_file({"run_id": run_id, "ir_path": ir_path})
    if err is not None or ir_p is None:
        raise ValueError((err or {}).get("message") or "缺少解析结果 ir.json")

    art_dir = _ap._run_artifact_dir(run_id) if run_id else _ap.WORK
    plan_path = art_dir / "furniture_plan.json"
    plan = _ap.core.plan_furniture_from_ir(ir_p, out_json=plan_path, catalog_path=catalog_path)
    if not plan.get("ok"):
        raise ValueError(plan.get("error") or "家具库匹配失败")

    imported_stf = False
    target_evo = evo_str
    if not routing.get("has_room"):
        stf_p = _ap._run_artifact_file(run_id, "room.stf") if run_id else (art_dir / "room.stf")
        if not stf_p.is_file():
            mk = _ap.core.make_inputs(str(ir_p), art_dir)
            if not mk.get("ok"):
                raise RuntimeError(mk.get("error") or "生成 STF 失败")
            stf_p = Path(mk["stf"])
        _ap._registry_call("dialux.real.import_stf", {"stf": str(stf_p)})
        imported_stf = True
        room_evo = art_dir / "room.evo"
        if room_evo.is_file():
            target_evo = str(room_evo)

    items = list(plan.get("items") or [])
    placed = 0
    failed = 0
    errors: list[str] = []
    job = _ap._REAL_JOBS.get(run_id or "") if run_id else None

    for idx, rec in enumerate(items, start=1):
        if job and job.get("cancel_requested"):
            raise RuntimeError(f"用户中止：已完成 {placed}/{len(items)} 件家具")
        payload = {
            "id": rec["id"],
            "room_id": rec["room_id"],
            "bbox": rec["bbox"],
            "height_m": rec["height_m"],
        }
        try:
            _ap._registry_call("dialux.real.place_furniture", {"furniture": payload})
            placed += 1
        except Exception as exc:  # noqa: BLE001 - 单件失败记录后继续其余家具，最终统计给用户
            failed += 1
            errors.append(f"[{idx}/{len(items)}] {rec['id']}: {str(exc)[-120:]}")

    if items and placed == 0:
        raise RuntimeError(f"家具装填全部失败（0/{len(items)}）：{'; '.join(errors[:3])}")

    evo_after = (
        _ap.core.inspect_evo_fast(target_evo)
        if target_evo and Path(target_evo).expanduser().is_file()
        else None
    )
    evo_furn = evo_after.get("furniture_count") if isinstance(evo_after, dict) and evo_after.get("ok") else None

    return {
        "ok": True,
        "mode": routing["mode"],
        "skipped_furniture": False,
        "imported_stf": imported_stf,
        "furniture_plan_path": str(plan_path),
        "catalog_source": plan.get("catalog_source"),
        "furniture_planned": len(items),
        "furniture_placed": placed,
        "furniture_failed": failed,
        "errors": errors[:5],
        "evo": target_evo,
        "evo_furniture_count": evo_furn,
        "message": (
            f"已完成场景装填（STF={'已建房' if imported_stf else '复用'} · "
            f"家具 {placed}/{len(items)} 件"
            + (f" · .evo 实测 {evo_furn} 件" if evo_furn is not None else "")
            + "）"
        ),
    }


def _run_scene_job(run_id: str, body: dict) -> None:
    import app_real

    job = _ap._REAL_JOBS[run_id]
    app_real.set_step_sink(lambda ev: _ap._append_step(job, ev))
    cleaned = False

    def _cleanup() -> None:
        nonlocal cleaned
        if cleaned:
            return
        cleaned = True
        _ap._release_all_input_keys()
        _ap._end_activity(run_id, "场景装填收尾")
        app_real.set_step_sink(None)

    try:
        receipt = _setup_scene(
            run_id,
            evo=body.get("evo"),
            ir_path=body.get("ir_path") or body.get("ir"),
            catalog_path=body.get("catalog_path"),
            force_furniture=bool(body.get("force_furniture", False)),
        )
        if receipt.get("skipped_furniture"):
            _ap._append_step(job, {
                "name": "scene-skip-furniture",
                "title": "检测到现成家具，已跳过家具生成",
                "ok": True,
                "detail": receipt.get("message") or "",
                "progress": 100.0,
            })
        try:
            _ap._note_action(
                run_id,
                stage="inputs_ready",
                details={"scene_setup": receipt},
                receipt={
                    "action": "setup_scene",
                    "ok": bool(receipt.get("ok")),
                    "detail": receipt.get("message") or "",
                },
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[setup_scene] manifest update failed: {exc}", flush=True)
        _cleanup()
        _ap._job_done(job, receipt, run_id=run_id)
    except Exception as exc:  # noqa: BLE001
        _ap._job_failed(run_id, job, exc, "setup_scene", cleanup=_cleanup)
    finally:
        _cleanup()
        with _ap._REAL_LOCK:
            if _ap._REAL_ACTIVE == run_id:
                _ap._REAL_ACTIVE = None


def _start_scene_job(body: dict) -> str:
    evo = str(body.get("evo") or "").strip()
    rid = str(body.get("run_id") or "").strip()
    ir_raw = str(body.get("ir_path") or body.get("ir") or "").strip()
    if not evo and not rid and not ir_raw:
        raise ValueError("缺少参数：请先解析图纸（run_id/ir）或指定工程 .evo")
    run_id = _ap._reserve_real("real:setup_scene", body, "setup_scene")
    _ap.threading.Thread(
        target=_run_scene_job,
        args=(run_id, dict(body)),
        daemon=True,
        name=f"scene-{run_id}",
    ).start()
    return run_id
