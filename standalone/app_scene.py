"""场景智能分流、已有 .evo 原地换型与家具自动装填领域模块（v1.11.0）。

1. `.evo` 快检分流：已有家具则跳过家具生成；有房间无家具则仅补装家具；无房间无家具则 STF 建房 + 批量装填；
2. 家具匹配预览（`POST /api/furniture/match`）：结合 494 条外置目录给出类别与合理高度；
3. 真机自动建房装家具（`POST /api/real/setup_scene`）：自动拉起 DIALux、逐件调 `dialux.real.place_furniture`（末件保存）并拆包复核；
4. 已有 `.evo` 原地换型（`POST /api/real/replace_in_evo`）：不依赖 DXF、严禁重导 STF、100% 保留房间与家具，按「旧灯型 → 新 IES」原地换型。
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


def _plan_furniture_for_run(
    ir_p: Path, *, art_dir: Path, out_json: Path, catalog_path: str | Path | None = None
) -> dict:
    """调用家具匹配；若 artifacts/furniture/ 存在则透传 model_dir 供 A 档 .3ds 兜底。"""
    import inspect
    import core_report

    fn = _ap.core.plan_furniture_from_ir
    furn_dir = art_dir / "furniture"
    if not furn_dir.is_dir():
        alt = ir_p.parent / "furniture"
        if alt.is_dir():
            furn_dir = alt
    if furn_dir.is_dir():
        if "model_dir" in inspect.signature(fn).parameters:
            return fn(ir_p, out_json=out_json, catalog_path=catalog_path, model_dir=furn_dir)
        if fn is core_report.plan_furniture_from_ir:
            try:
                ir = json.loads(ir_p.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                return {"ok": False, "code": "invalid_ir", "error": f"IR 读不了：{exc}"}
            _ap.core._ensure_optiflow_summary()
            from optiflow.furniture_catalog import plan_furniture_from_ir as _of_plan
            kw: dict = {"catalog_path": catalog_path}
            if "model_dir" in inspect.signature(_of_plan).parameters:
                kw["model_dir"] = furn_dir
            res = _of_plan(ir, **kw)
            out_json.parent.mkdir(parents=True, exist_ok=True)
            out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            return {**res, "path": str(out_json)}
    return fn(ir_p, out_json=out_json, catalog_path=catalog_path)


def _furniture_match(b: dict) -> tuple[int, dict]:
    """POST /api/furniture/match：匹配 IR 家具到 DIALux 家具库类别与高度。"""
    _, ir_path, err = _resolve_ir_file(b)
    if err is not None or ir_path is None:
        return 400, (err or _ap._fail("missing_ir", "缺少 ir 路径"))

    run_id = _ap._ensure_run(b, kind="furniture_match")
    art_dir = _ap._run_artifact_dir(run_id)
    out_json = art_dir / "furniture_plan.json"
    res = _plan_furniture_for_run(ir_path, art_dir=art_dir, out_json=out_json, catalog_path=b.get("catalog_path"))
    if not res.get("ok"):
        return 400, _ap._fail(str(res.get("code") or "furniture_match_failed"),
                               str(res.get("error") or "家具匹配失败"), run_id=run_id)
    res = _ap.core.normalize_furniture_plan(res)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    bt = res.get("by_tier") or {"B": 0, "A": 0, "Cuboid": 0}

    _ap._note_action(
        run_id,
        artifacts=[{"key": "furniture_plan", "path": str(out_json), "source": "input", "step": "furniture_match"}],
        details={"furniture_match": {
            "schema_version": res.get("schema_version"),
            "count": res.get("count", 0),
            "by_category": res.get("by_category") or {},
            "by_tier": bt,
            "catalog_source": res.get("catalog_source"),
            "catalog_sha256": res.get("catalog_sha256"),
        }},
        receipt={
            "action": "furniture_match",
            "ok": True,
            "detail": (
                f"匹配 {res.get('count', 0)} 件家具（B:{bt.get('B', 0)}/A:{bt.get('A', 0)}/"
                f"Cuboid:{bt.get('Cuboid', 0)} · 来源 {res.get('catalog_source')}）"
            ),
        },
    )
    return 200, {**res, "run_id": run_id, "plan_path": str(out_json)}


def _ensure_dialux_running(evo_path: str | None = None) -> bool:
    """若 DIALux 尚未运行则拉起（可带现有 .evo 或空白启动）。"""
    if _ap._dialux_pids():
        return False
    launch_evo = ""
    if evo_path and Path(str(evo_path)).expanduser().is_file():
        launch_evo = str(Path(str(evo_path)).expanduser())
    _ap._registry_call("dialux.real.launch_dialux", {"evo": launch_evo})
    return True


def _place_furniture_batch(
    run_id: str | None,
    *,
    evo: str | None = None,
    ir_path: str | None = None,
    catalog_path: str | None = None,
) -> dict:
    """按 IR 匹配结果逐件摆入 Cuboid 家具（仅末件保存），并回读 `.evo` 家具计数。"""
    _, ir_p, err = _resolve_ir_file({"run_id": run_id, "ir_path": ir_path})
    if err is not None or ir_p is None:
        raise ValueError((err or {}).get("message") or "缺少解析结果 ir.json")

    art_dir = _ap._run_artifact_dir(run_id) if run_id else _ap.WORK
    plan_path = art_dir / "furniture_plan.json"
    plan = _plan_furniture_for_run(ir_p, art_dir=art_dir, out_json=plan_path, catalog_path=catalog_path)
    if not plan.get("ok"):
        raise ValueError(plan.get("error") or "家具库匹配失败")
    plan = _ap.core.normalize_furniture_plan(plan)
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    by_tier = dict(plan.get("by_tier") or {"B": 0, "A": 0, "Cuboid": 0})
    hit_tiers = {"B": 0, "A": 0, "Cuboid": 0}
    furniture_tiers: list[dict] = []

    items = list(plan.get("items") or [])
    if not items:
        evo_after = _ap.core.inspect_evo_fast(evo) if evo and Path(evo).expanduser().is_file() else None
        evo_furn = evo_after.get("furniture_count") if isinstance(evo_after, dict) and evo_after.get("ok") else None
        return {
            "ok": True, "furniture_plan_path": str(plan_path), "catalog_source": plan.get("catalog_source"),
            "furniture_planned": 0, "furniture_placed": 0, "furniture_failed": 0,
            "by_tier": by_tier, "hit_tiers": hit_tiers, "furniture_tiers": furniture_tiers,
            "errors": [], "evo": evo, "evo_furniture_count": evo_furn,
        }

    placed, failed, errors = 0, 0, []
    job = _ap._REAL_JOBS.get(run_id or "") if run_id else None
    total = len(items)

    for idx, rec in enumerate(items, start=1):
        if job and job.get("cancel_requested"):
            raise RuntimeError(f"用户中止：已完成 {placed}/{total} 件家具")
        payload = {"id": rec["id"], "room_id": rec["room_id"], "bbox": rec["bbox"], "height_m": rec["height_m"]}
        for k in _ap.core.FURNITURE_PASSTHROUGH_KEYS:
            if rec.get(k) is not None:
                payload[k] = rec[k]
        cat_name = ((rec.get("catalog_entry") or {}).get("ui_name") if isinstance(rec.get("catalog_entry"), dict) else None) or rec.get("matched_name")
        try:
            call_res = _ap._registry_call("dialux.real.place_furniture", {"furniture": payload, "save": idx == total})
            cdict = call_res if isinstance(call_res, dict) else {}
            req_t = _ap.core.normalize_furniture_tier(cdict.get("requested_tier") or rec.get("tier"))
            hit_t = _ap.core.normalize_furniture_tier(cdict.get("hit_tier") or req_t)
            trace = cdict.get("tier_trace") if isinstance(cdict.get("tier_trace"), list) else [hit_t]
            hit_tiers[hit_t] = hit_tiers.get(hit_t, 0) + 1
            furniture_tiers.append({
                "id": rec["id"], "category": rec.get("category"), "requested_tier": req_t,
                "hit_tier": hit_t, "tier_trace": trace, "ok": True,
                "catalog_name": cat_name, "tier_reason": rec.get("tier_reason"),
            })
            placed += 1
        except Exception as exc:  # noqa: BLE001 - 单件失败记录后继续其余家具，最终统计给用户
            failed += 1
            err_msg = str(exc)[-120:]
            errors.append(f"[{idx}/{total}] {rec['id']}: {err_msg}")
            furniture_tiers.append({
                "id": rec["id"], "category": rec.get("category"),
                "requested_tier": _ap.core.normalize_furniture_tier(rec.get("tier")),
                "hit_tier": None, "tier_trace": [], "ok": False,
                "catalog_name": cat_name, "tier_reason": rec.get("tier_reason"), "error": err_msg,
            })

    if placed == 0:
        raise RuntimeError(f"家具装填全部失败（0/{total}）：{'; '.join(errors[:3])}")

    evo_after = _ap.core.inspect_evo_fast(evo) if evo and Path(evo).expanduser().is_file() else None
    evo_furn = evo_after.get("furniture_count") if isinstance(evo_after, dict) and evo_after.get("ok") else None
    return {
        "ok": True, "furniture_plan_path": str(plan_path), "catalog_source": plan.get("catalog_source"),
        "furniture_planned": total, "furniture_placed": placed, "furniture_failed": failed,
        "by_tier": by_tier, "hit_tiers": hit_tiers, "furniture_tiers": furniture_tiers,
        "errors": errors[:5], "evo": evo, "evo_furniture_count": evo_furn,
    }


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
            "ok": True, "mode": routing["mode"], "skipped_furniture": True,
            "imported_stf": False, "auto_launched": False,
            "furniture_count": routing["furniture_count"],
            "furniture_planned": 0, "furniture_placed": 0, "furniture_failed": 0,
            "by_tier": {"B": 0, "A": 0, "Cuboid": 0},
            "hit_tiers": {"B": 0, "A": 0, "Cuboid": 0},
            "furniture_tiers": [], "evo": evo_str, "message": routing["message"],
        }

    _, ir_p, err = _resolve_ir_file({"run_id": run_id, "ir_path": ir_path})
    if err is not None or ir_p is None:
        raise ValueError((err or {}).get("message") or "缺少解析结果 ir.json")

    art_dir = _ap._run_artifact_dir(run_id) if run_id else _ap.WORK
    auto_launched = _ensure_dialux_running(evo_str if routing.get("has_room") else None)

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

    batch = _place_furniture_batch(run_id, evo=target_evo, ir_path=str(ir_p), catalog_path=catalog_path)
    evo_furn = batch.get("evo_furniture_count")
    ht = batch.get("hit_tiers") or {"B": 0, "A": 0, "Cuboid": 0}
    return {
        "ok": True, "mode": routing["mode"], "skipped_furniture": False,
        "imported_stf": imported_stf, "auto_launched": auto_launched,
        "furniture_plan_path": batch.get("furniture_plan_path"), "catalog_source": batch.get("catalog_source"),
        "furniture_planned": batch["furniture_planned"], "furniture_placed": batch["furniture_placed"],
        "furniture_failed": batch["furniture_failed"],
        "by_tier": batch.get("by_tier") or {"B": 0, "A": 0, "Cuboid": 0},
        "hit_tiers": ht, "furniture_tiers": batch.get("furniture_tiers") or [],
        "errors": batch.get("errors") or [], "evo": target_evo, "evo_furniture_count": evo_furn,
        "message": (
            f"已完成场景装填（STF={'已建房' if imported_stf else '复用'} · "
            f"家具 {batch['furniture_placed']}/{batch['furniture_planned']} 件"
            f"（B:{ht.get('B', 0)}/A:{ht.get('A', 0)}/Cuboid:{ht.get('Cuboid', 0)}）"
            + (f" · .evo 实测 {evo_furn} 件" if evo_furn is not None else "")
            + "）"
        ),
    }


def _resolve_mapping_target(mapping: dict, by_sku: dict[str, dict]) -> tuple[str, str, str]:
    """解析单条原地换型映射的目标 `(ies_path, target_model_name, ies_sha256)`。"""
    sku = str(mapping.get("sku") or mapping.get("model") or "").strip()
    ies = str(mapping.get("ies_path") or "").strip()
    want = str(mapping.get("ies_sha256") or "").strip()
    proto_name = str(mapping.get("prototype_name") or mapping.get("model") or sku).strip()
    if not ies and sku:
        row = by_sku.get(sku)
        if row:
            ies = str(row.get("ies_path") or "").strip()
            want = want or str(row.get("ies_sha256") or "").strip()
            proto_name = proto_name or str(row.get("model") or row.get("sku") or sku).strip()
    if not ies or not Path(ies).expanduser().is_file():
        raise ValueError(f"找不到目标灯具 IES 文件（sku={sku or '?'}）：{ies or '未提供'}")
    ies_resolved = str(Path(ies).expanduser())
    if want:
        check = _ap._verify_ies_fingerprint(ies_resolved, want)
        if not check.get("ok"):
            raise _ap._IdentityError(check.get("message") or "IES 指纹校验没通过")
    if not proto_name:
        proto_name = Path(ies_resolved).stem
    return ies_resolved, proto_name, want


def _replace_in_evo(
    run_id: str | None,
    *,
    evo: str,
    mappings: list[dict],
    assume_selected: bool = False,
) -> dict:
    """在已有 `.evo` 工程里按「旧灯型 → 新 IES」原地换型，绝不重导 STF、不碰家具。"""
    evo_str = str(evo or "").strip()
    if not evo_str:
        raise ValueError("缺少工程 .evo 路径")
    evo_path = Path(evo_str).expanduser()
    if not evo_path.is_file():
        raise ValueError(f"找不到 .evo 工程文件：{evo_str}")
    if not isinstance(mappings, list) or not mappings:
        raise ValueError("请至少为 1 个现有灯型选择要更换的新型号")

    info = _ap.core.inspect_evo_fast(str(evo_path))
    if not isinstance(info, dict) or not info.get("ok"):
        raise ValueError(str((info or {}).get("error") or f"无法解析 .evo 工程：{evo_path.name}"))
    if not info.get("has_room") or int(info.get("luminaire_count") or 0) <= 0:
        raise ValueError(f"工程 {evo_path.name} 内没有可替换的房间/灯具，请先从图纸建房配灯")

    cat = _ap._lamp_catalog({})
    by_sku: dict[str, dict] = {}
    for r in (cat.get("items") or []):
        if r.get("sku"):
            by_sku[str(r["sku"]).strip()] = r
        if r.get("model"):
            by_sku.setdefault(str(r["model"]).strip(), r)

    resolved: list[dict] = []
    for idx, m in enumerate(mappings, start=1):
        if not isinstance(m, dict):
            raise ValueError(f"第 {idx} 条换型映射不是对象")
        src_proto = str(m.get("source_prototype") or m.get("source_key") or "").strip()
        if not src_proto and not assume_selected:
            raise ValueError(f"第 {idx} 条映射缺少原工程灯型名 source_prototype")
        ies, proto_name, want = _resolve_mapping_target(m, by_sku)
        resolved.append({
            "source_prototype": src_proto or "(selected)",
            "source_ordinal": int(m.get("source_ordinal") or 0),
            "ies": ies,
            "prototype_name": proto_name,
            "ies_sha256": want or None,
        })

    before_furn = int(info.get("furniture_count") or 0)
    before_elems = int(info.get("luminaire_count") or 0)
    auto_launched = _ensure_dialux_running(str(evo_path))

    calls: list[dict] = []
    for item in resolved:
        params: dict = {
            "ies": item["ies"],
            "source_prototype": item["source_prototype"],
            "prototype_name": item["prototype_name"],
            "assume_selected": bool(assume_selected),
            "scope": "selected" if assume_selected else "all",
        }
        if item["source_ordinal"] > 0:
            params["source_ordinal"] = item["source_ordinal"]
        rec = _ap._registry_call("dialux.real.replace_luminaires", params)
        steps = (rec.get("data") or {}).get("steps") if isinstance(rec.get("data"), dict) else rec.get("steps")
        calls.append({
            "source_prototype": item["source_prototype"],
            "target_model": item["prototype_name"],
            "ies": item["ies"],
            "steps": steps,
            "ok": bool(rec.get("ok", True)),
        })

    after = _ap.core.inspect_evo_fast(str(evo_path))
    after_furn = int(after.get("furniture_count") or 0) if isinstance(after, dict) and after.get("ok") else None
    after_elems = int(after.get("luminaire_count") or 0) if isinstance(after, dict) and after.get("ok") else None
    after_protos = int(after.get("prototype_count") or 0) if isinstance(after, dict) and after.get("ok") else None
    preserved = (after_furn >= before_furn) if after_furn is not None else None
    verdict = "原地换型完成（家具已保留）"
    if preserved is False:
        verdict = f"警告：家具数从 {before_furn} 变为 {after_furn}"
    elif after_elems is not None and after_elems != before_elems:
        verdict = f"灯数从 {before_elems} 变为 {after_elems}（请核对工程）"

    return {
        "ok": all(c["ok"] for c in calls),
        "mode": "replace_in_evo",
        "imported_stf": False,
        "auto_launched": auto_launched,
        "evo": str(evo_path),
        "models": len(calls),
        "calls": calls,
        "furniture_before": before_furn,
        "furniture_after": after_furn,
        "furniture_preserved": preserved,
        "elements_before": before_elems,
        "elements_after": after_elems,
        "prototypes_after": after_protos,
        "verdict": verdict,
        "message": f"已在 {evo_path.name} 原地替换 {len(calls)} 个灯型（家具 {before_furn} → {after_furn if after_furn is not None else '?'} 件）",
    }


def _run_evo_replace_job(run_id: str, body: dict) -> None:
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
        _ap._end_activity(run_id, "原地换型收尾")
        app_real.set_step_sink(None)

    try:
        receipt = _replace_in_evo(
            run_id,
            evo=str(body.get("evo") or ""),
            mappings=list(body.get("mappings") or []),
            assume_selected=bool(body.get("assume_selected")),
        )
        try:
            _ap._note_action(
                run_id,
                stage="inputs_ready",
                artifacts=[{"key": "dialux_project", "path": str(receipt["evo"]),
                            "source": "dialux_project", "step": "replace_in_evo"}],
                details={
                    "real": {"action": "replace_in_evo", "ok": bool(receipt.get("ok"))},
                    "replace_in_evo": receipt,
                    "project": {"evo": str(receipt["evo"])},
                },
                receipt={
                    "action": "replace_in_evo",
                    "ok": bool(receipt.get("ok")),
                    "detail": receipt.get("message") or receipt.get("verdict") or "",
                },
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[replace_in_evo] manifest update failed: {exc}", flush=True)
        _cleanup()
        _ap._job_done(job, receipt, run_id=run_id)
    except Exception as exc:  # noqa: BLE001
        _ap._job_failed(run_id, job, exc, "replace_in_evo", cleanup=_cleanup)
    finally:
        _cleanup()
        with _ap._REAL_LOCK:
            if _ap._REAL_ACTIVE == run_id:
                _ap._REAL_ACTIVE = None


def _start_evo_replace_job(body: dict) -> str:
    evo = str(body.get("evo") or "").strip()
    if not evo or not Path(evo).expanduser().is_file():
        raise ValueError("缺少有效的工程 .evo 文件路径")
    mappings = body.get("mappings")
    if not isinstance(mappings, list) or not mappings:
        raise ValueError("请至少为 1 个现有灯型选择目标型号")
    cat = _ap._lamp_catalog({})
    by_sku: dict[str, dict] = {}
    for r in (cat.get("items") or []):
        if r.get("sku"):
            by_sku[str(r["sku"]).strip()] = r
        if r.get("model"):
            by_sku.setdefault(str(r["model"]).strip(), r)
    assume_selected = bool(body.get("assume_selected"))
    for idx, m in enumerate(mappings, start=1):
        if not isinstance(m, dict):
            raise ValueError(f"第 {idx} 条换型映射格式无效")
        if not str(m.get("source_prototype") or m.get("source_key") or "").strip() and not assume_selected:
            raise ValueError(f"第 {idx} 条映射缺少原灯型名 source_prototype")
        _resolve_mapping_target(m, by_sku)
    run_id = _ap._reserve_real("real:replace_in_evo", body, "replace_in_evo")
    _ap.threading.Thread(
        target=_run_evo_replace_job,
        args=(run_id, dict(body)),
        daemon=True,
        name=f"replace-evo-{run_id}",
    ).start()
    return run_id


def _guard_stf_overwrite(evo: str | None) -> None:
    """若传入的 `.evo` 已有家具，禁止重导 STF 覆写，保护原场景。"""
    if not evo or not Path(evo).expanduser().is_file():
        return
    evo_info = _ap.core.inspect_evo_fast(evo)
    furn_n = int((evo_info or {}).get("furniture_count") or 0) if isinstance(evo_info, dict) and evo_info.get("ok") else 0
    if furn_n > 0:
        raise ValueError(
            f"工程 {Path(evo).name} 已有 {furn_n} 件家具，禁止重导 STF 覆写；"
            "请点「在原工程原地换型（保留家具）」，或清空工程 .evo 栏从图纸新建"
        )


def _append_furniture_to_receipt(
    res: dict, run_id: str | None, *, evo: str | None, ir_path: str | None, plan: dict
) -> None:
    """从零建房换灯完成后，按需把图纸家具批量装入 `.evo` 并写入回执。"""
    furn_ir = ir_path or str(plan.get("ir") or "").strip() or None
    furn = _place_furniture_batch(run_id, evo=evo, ir_path=furn_ir)
    res.update({
        "furniture_planned": furn["furniture_planned"],
        "furniture_placed": furn["furniture_placed"],
        "furniture_failed": furn["furniture_failed"],
        "by_tier": furn.get("by_tier") or {"B": 0, "A": 0, "Cuboid": 0},
        "hit_tiers": furn.get("hit_tiers") or {"B": 0, "A": 0, "Cuboid": 0},
        "furniture_tiers": furn.get("furniture_tiers") or [],
        "evo_furniture_count": furn["evo_furniture_count"],
    })


def _attach_plan_ir(payload: dict, plan: Path) -> None:
    if payload.get("ir_path"):
        return
    try:
        plan_ir = str(json.loads(plan.read_text(encoding="utf-8")).get("ir") or "").strip()
        if plan_ir and Path(plan_ir).is_file():
            payload["ir_path"] = plan_ir
    except (OSError, ValueError):
        pass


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


def _parse_query_dict(raw_path_or_query: str | dict) -> dict[str, str]:
    if isinstance(raw_path_or_query, dict):
        return {str(k): str(v) for k, v in raw_path_or_query.items() if v is not None}
    from urllib.parse import parse_qs, urlparse

    qs = parse_qs(urlparse(str(raw_path_or_query or "")).query)
    return {k: (v[0] if v else "") for k, v in qs.items()}


def _meta_scene3d_get(raw_path_or_query: str | dict) -> tuple[int, dict]:
    """GET /api/meta/scene3d?run_id=... — 与 /api/photometry/evaluate 同口径（spacing=0.5, margin=0.5）。"""
    try:
        query = _parse_query_dict(raw_path_or_query)
        _ap.core._ensure_optiflow_summary()
        from optiflow.algo.photometry_eval import CALIBRATION_STATUS, evaluate_ies_field
        from optiflow.eval_plan import _extract_spaces_and_main

        rid = str(query.get("run_id") or "").strip()
        if not rid:
            return 400, _ap._fail("missing_run_id", "缺少 run_id 参数")

        ir_obj = _ap._read_json_opt(_ap._run_artifact_file(rid, "ir.json"))
        if ir_obj is None:
            return 400, _ap._fail("missing_ir", f"运行 {rid} 缺少 ir.json")

        lp_obj = _ap._read_json_opt(_ap._run_artifact_file(rid, "lamp_plan.json"))
        ctx_obj = _ap._read_json_opt(_ap._run_artifact_file(rid, "interior.json")) or {}
        fplan_obj = _ap._read_json_opt(_ap._run_artifact_file(rid, "furniture_plan.json")) or {}
        fplan_by_id = {
            str(it.get("id") or ""): it
            for it in (fplan_obj.get("items") or [])
            if isinstance(it, dict) and it.get("id")
        }

        _, main = _extract_spaces_and_main(ir_obj)
        workplane_m = float(query.get("workplane_m") or 0.75)
        spacing = float(query.get("spacing") or 0.5)
        margin = float(query.get("margin") or 0.5)
        maintenance_factor = float(query.get("maintenance_factor") or 0.80)
        occlusion = str(query.get("occlusion", "true")).strip().lower() not in ("0", "false", "no")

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
            fid = str(rec.get("id") or rec.get("name") or f"furn-{i + 1}")
            rec.setdefault("id", fid)
            rec.setdefault("height_m", float(rec.get("height_m") or rec.get("z") or workplane_m))
            matched = fplan_by_id.get(fid)
            if matched:
                for k in ("tier", "placement_mode", "tier_reason", "category", "matched_name", "catalog_entry"):
                    if matched.get(k) is not None:
                        rec.setdefault(k, matched[k])
            furniture.append(rec)

        heatmap = None
        if scene["fixtures"]:
            ev = evaluate_ies_field(
                scene["room_polygon"],
                scene["fixtures"],
                area_m2=scene["area_m2"] or None,
                workplane_m=workplane_m,
                spacing=spacing,
                margin=margin,
                maintenance_factor=maintenance_factor,
                desks=scene["desks"] or None,
                occlusion=occlusion,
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
                "predicted_min_lx": ev.get("predicted_min_lx"),
                "predicted_max_lx": ev.get("predicted_max_lx"),
                "predicted_u0": ev.get("predicted_u0"),
                "predicted_lpd_w_m2": ev.get("predicted_lpd_w_m2"),
                "spacing": spacing,
                "margin": margin,
                "maintenance_factor": maintenance_factor,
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
            "furniture_by_tier": fplan_obj.get("by_tier"),
            "luminaires": scene["lum_meta"],
            "heatmap": heatmap,
            "source_track": "predicted",
            "calibration_status": CALIBRATION_STATUS,
        }
    except Exception as exc:  # noqa: BLE001
        return 500, _ap._fail("meta_scene3d_failed", f"3D 轴测场景读取失败：{exc}"[-300:])
