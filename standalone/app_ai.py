# -*- coding: utf-8 -*-
"""v1.0.0 Phase 7：大模型能力（用途识别 / 受控改参 / 国标 RAG / 深度选灯 diff）与多项目工作区元数据。

设计纪律：
1. 无大模型配置时 100% 离线确定性自足：所有能力皆可不依赖远端 API 独立运行。
2. 严禁大模型直接改写 IR / STF / criteria；任何改参或优化只输出结构化 diff 供人审。
3. 模型配置存于运行数据根 ``BASE/ai_config.json``，绝不落仓内且不回传明文 key。
"""
from __future__ import annotations

import json
from pathlib import Path

from app_ctx import _ap


def _ai_cfg_path() -> Path:
    return Path(_ap.BASE) / "ai_config.json"


def _ws_meta_path() -> Path:
    return Path(_ap.BASE) / "workspace_meta.json"


def _load_raw_ai_cfg() -> dict:
    p = _ai_cfg_path()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _public_ai_cfg(raw: dict) -> dict:
    _ap.core._ensure_optiflow_summary()
    from optiflow.llm_client import resolve_llm_config

    cfg = resolve_llm_config(raw)
    return {
        "ok": True,
        "configured": cfg["configured"],
        "enabled": cfg["enabled"],
        "base_url": cfg["base_url"],
        "model": cfg["model"],
        "has_api_key": cfg["has_api_key"],
        "mode": "llm" if cfg["configured"] else "offline_deterministic",
    }


def _ai_config_get() -> tuple[int, dict]:
    return 200, _public_ai_cfg(_load_raw_ai_cfg())


def _ai_config_post(b: dict) -> tuple[int, dict]:
    _ap.core._ensure_optiflow_summary()
    from optiflow.llm_client import probe_llm

    action = str(b.get("action") or "save").strip().lower()
    raw = _load_raw_ai_cfg()
    updated = dict(raw)
    for k in ("enabled", "base_url", "model"):
        if k in b and b[k] is not None:
            updated[k] = b[k]
    if b.get("clear_api_key"):
        updated.pop("api_key", None)
    elif b.get("api_key"):
        updated["api_key"] = str(b["api_key"]).strip()

    if action == "test":
        probe = probe_llm(updated)
        return 200, {**probe, **_public_ai_cfg(updated), "probe": probe}

    p = _ai_cfg_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
    return 200, _public_ai_cfg(updated)


def _ai_infer_purpose(b: dict) -> tuple[int, dict]:
    _ap.core._ensure_optiflow_summary()
    from optiflow.purpose_infer import infer_room_and_furniture_purpose

    rid = str(b.get("run_id") or "").strip() or None
    ir_obj = b.get("ir") if isinstance(b.get("ir"), dict) else None
    if ir_obj is None:
        _, ir_path, _, err = _ap._resolve_ir_and_plan(b, kind="infer_purpose")
        if err is not None or ir_path is None:
            return 400, (err or _ap._fail("missing_ir", "缺少 ir 路径（先解析图纸或传 run_id）"))
        ir_obj = json.loads(Path(ir_path).read_text(encoding="utf-8"))

    res = infer_room_and_furniture_purpose(
        ir_obj,
        user_hint=str(b.get("hint") or b.get("user_hint") or ""),
        llm_config=_load_raw_ai_cfg(),
    )
    if rid:
        res["run_id"] = rid
    return 200, res


def _ai_intent(b: dict) -> tuple[int, dict]:
    _ap.core._ensure_optiflow_summary()
    from optiflow.intent_actions import parse_controlled_intent

    text = str(b.get("text") or "").strip()
    if not text:
        return 400, _ap._fail("missing_text", "先输入参数调整或选灯需求描述")

    cur_state = dict(b.get("current_state") or {})
    if "criteria" not in cur_state:
        rules, _ = _ap.criteria_mod.effective(_ap.WORK)
        cur_state["criteria"] = {k: (v.get("value") if isinstance(v, dict) else v) for k, v in rules.items()}

    res = parse_controlled_intent(
        text,
        current_state=cur_state,
        llm_config=_load_raw_ai_cfg(),
    )
    return 200, res


def _ai_gb_search(b: dict) -> tuple[int, dict]:
    _ap.core._ensure_optiflow_summary()
    from optiflow.gb_rag import search_gb_clauses

    query = str(b.get("query") or b.get("q") or "").strip()
    top_k = int(b.get("top_k") or 5)
    lib_dir = Path(_ap.WORK) / "criteria_lib"
    return 200, search_gb_clauses(query, lib_dir=lib_dir, top_k=top_k)


def _ai_deep_optimize(b: dict) -> tuple[int, dict]:
    """Task 7.4 AI 深度优化档：生成选灯 + DALI 调光结构化 diff，绝不未审落盘。"""
    _ap.core._ensure_optiflow_summary()
    from optiflow.llm_client import chat_json, resolve_llm_config

    rid = str(b.get("run_id") or "").strip() or None
    target_lx = float(b.get("target_lx") or 300.0)
    target_u0 = float(b.get("target_u0") or 0.60)
    code, rec = _ap._lamp_recommend({**b, "top_k": int(b.get("top_k") or 3)})
    if code != 200 or not rec.get("ok"):
        return code, rec

    plans = rec.get("plans") or []
    if not plans:
        return 400, _ap._fail("no_candidate_plans", "内置灯库无满足 IES 就绪条件的可选方案")

    best = plans[0]
    ir_path = rec.get("ir_path")
    dim_preview = None
    try:
        # 构造临时内存 lamp_plan 做调光试算，不覆写磁盘 lamp_plan.json
        tmp_groups = []
        for g in best.get("groups") or []:
            tmp_groups.append({
                "id": g.get("group_id"),
                "space": g.get("space") or "",
                "symbol": g.get("symbol"),
                "kind": g.get("kind"),
                "count": g.get("count"),
                "sku": g.get("sku"),
                "model": g.get("model"),
                "ies_path": g.get("ies_path"),
                "ies_sha256": g.get("ies_sha256"),
            })
        dim_preview = _ap.core.optimize_dimming_from_run(
            ir_path,
            lamp_plan={"kind": "lamp_plan", "groups": tmp_groups},
            out_dir=None,
            target_lx=target_lx,
            target_u0=target_u0,
            group_by_model=True,
        )
    except Exception:  # noqa: BLE001
        dim_preview = None

    cfg = resolve_llm_config(_load_raw_ai_cfg())
    mode = "offline_fallback"
    rationale = (
        f"按离线确定性最优叠加挑选「{best.get('label')}」"
        + (
            f"，结合分组 DALI 调光预计节能 {dim_preview['delta']['power_saving_pct']}%"
            if isinstance(dim_preview, dict) and isinstance(dim_preview.get("delta"), dict)
            else ""
        )
        + "（未启用大模型时 100% 离线确定性完成；接通大模型可补充语义选型说明）"
    )
    selected_idx = 0
    if cfg["configured"]:
        summary_plans = [
            {
                "index": i,
                "label": p.get("label"),
                "avg_lx": p.get("predicted_avg_lx"),
                "u0": p.get("predicted_u0"),
                "lpd": p.get("predicted_lpd_w_m2"),
                "score": p.get("score"),
            }
            for i, p in enumerate(plans)
        ]
        llm_res = chat_json(
            '你是照明方案顾问。从候选中挑最优并输出 JSON：{"pick_index":0,"rationale":"中文理由"}',
            json.dumps({"target_lx": target_lx, "target_u0": target_u0, "candidates": summary_plans}, ensure_ascii=False),
            config=cfg,
        )
        if llm_res.get("ok"):
            mode = "llm"
            pi = int(llm_res["data"].get("pick_index") or 0)
            if 0 <= pi < len(plans):
                selected_idx = pi
                best = plans[pi]
            rationale = str(llm_res["data"].get("rationale") or rationale)

    diff = [
        {"field": "lamp_plan", "label": "推荐灯具组合", "before": "当前分组选型", "after": best.get("label")},
        {"field": "predicted_avg_lx", "label": "预估满功率照度", "before": "—", "after": f"{best.get('predicted_avg_lx')} lx"},
        {"field": "predicted_u0", "label": "预估均匀度 U₀", "before": "—", "after": str(best.get("predicted_u0"))},
    ]
    if isinstance(dim_preview, dict) and isinstance(dim_preview.get("after"), dict):
        aft = dim_preview["after"]
        dlt = dim_preview.get("delta") or {}
        diff.append({"field": "dimming_after", "label": "AI 联动调光预估", "before": "100%", "after": f"{aft.get('predicted_avg_lx')} lx · 节能 {dlt.get('power_saving_pct')}%"})

    return 200, {
        "ok": True,
        "run_id": rid,
        "mode": mode,
        "applied": False,
        "requires_confirmation": True,
        "selected_index": selected_idx,
        "recommended_plan": best,
        "dimming_preview": dim_preview,
        "diff": diff,
        "rationale": rationale,
    }


def _load_ws_meta() -> dict:
    p = _ws_meta_path()
    if not p.is_file():
        return {"archived": [], "titles": {}}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "archived": list(data.get("archived") or []),
                "titles": dict(data.get("titles") or {}),
            }
    except (OSError, ValueError):
        pass
    return {"archived": [], "titles": {}}


def _workspace_projects() -> tuple[int, dict]:
    runs = _ap._workflow().list_runs(None)
    meta = _load_ws_meta()
    archived_set = set(str(x) for x in meta.get("archived") or [])
    titles = meta.get("titles") or {}

    items = []
    for r in runs:
        rid = str(r.get("run_id") or "")
        is_arch = rid in archived_set
        items.append({
            **r,
            "archived": is_arch,
            "workspace_state": "archived" if is_arch else "active",
            "title": str(titles.get(rid) or r.get("dxf_name") or rid),
        })
    return 200, {
        "ok": True,
        "total": len(items),
        "active_count": sum(1 for x in items if not x["archived"]),
        "archived_count": sum(1 for x in items if x["archived"]),
        "projects": items,
    }


def _workspace_archive(b: dict) -> tuple[int, dict]:
    rid = str(b.get("run_id") or "").strip()
    if not rid:
        return 400, _ap._fail("missing_run_id", "缺少 run_id")
    meta = _load_ws_meta()
    arch = [str(x) for x in meta.get("archived") or []]
    archived_flag = bool(b.get("archived", True))
    if archived_flag and rid not in arch:
        arch.append(rid)
    elif not archived_flag:
        arch = [x for x in arch if x != rid]
    meta["archived"] = arch
    if b.get("title"):
        meta.setdefault("titles", {})[rid] = str(b["title"])[:80]
    p = _ws_meta_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    _, ws = _workspace_projects()
    return 200, {"ok": True, "run_id": rid, "archived": archived_flag, **ws}
