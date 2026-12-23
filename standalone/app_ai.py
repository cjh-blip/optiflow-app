# -*- coding: utf-8 -*-
"""v1.0.0 Phase 7：大模型能力（用途识别 / 受控改参 / 国标 RAG / 深度选灯 diff）与多项目工作区元数据。

设计纪律：
1. 无大模型配置时 100% 离线确定性自足：所有能力皆可不依赖远端 API 独立运行。
2. 严禁大模型直接改写 IR / STF / criteria；任何改参或优化只输出结构化 diff 供人审。
3. 模型配置存于运行数据根 ``BASE/ai_config.json``，绝不落仓内且不回传明文 key。
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

from app_ctx import _ap

_VISION_ARTIFACTS = {
    "overlay": ("overlay.svg", "核对图 (overlay.svg)"),
    "isolux": ("isolux_predicted.svg", "等照度热力图 (isolux_predicted.svg)"),
    "isolux_dimmed": ("isolux_dimmed.svg", "调光后热力图 (isolux_dimmed.svg)"),
    "c0": ("c0_orientation.svg", "C0 朝向图 (c0_orientation.svg)"),
    "ugr": ("ugr_lollipop.svg", "UGR 眩光分布图 (ugr_lollipop.svg)"),
}
_VISION_ALLOWED_MIMES = frozenset({"image/png", "image/jpeg", "image/webp", "application/pdf"})
_VISION_MAX_BYTES = 10 * 1024 * 1024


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
        "provider": cfg["provider"],
        "configured": cfg["configured"],
        "enabled": cfg["enabled"],
        "base_url": cfg["base_url"],
        "model": cfg["model"],
        "has_api_key": cfg["has_api_key"],
        "has_env_gemini_key": cfg["has_env_gemini_key"],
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
    for k in ("provider", "enabled", "base_url", "model"):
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


def _rasterize_svg_to_png_b64(svg_path: Path, *, dpi: int = 110) -> str:
    """用已装 PyMuPDF (fitz) 将运行产物 SVG 光栅化为 PNG 并 base64 编码。"""
    import fitz  # type: ignore[import-not-found]

    doc = fitz.open(stream=svg_path.read_bytes(), filetype="svg")
    try:
        pix = doc[0].get_pixmap(dpi=dpi)
        return base64.b64encode(pix.tobytes("png")).decode("ascii")
    finally:
        doc.close()


def _resolve_latest_svg_artifact(svg_name: str) -> tuple[str | None, Path | None]:
    """当请求未带 run_id 时，自动查找最近一次包含目标 SVG 的运行或工作目录副本。"""
    try:
        runs = _ap._workflow().list_runs(None)
    except Exception:  # noqa: BLE001
        runs = []
    for r in runs:
        cand_id = str(r.get("run_id") or "").strip()
        if not cand_id:
            continue
        p = _ap._run_artifact_file(cand_id, svg_name)
        if p is not None and p.is_file():
            return cand_id, p
    work_p = Path(_ap.WORK) / svg_name
    if work_p.is_file():
        return None, work_p
    return None, None


def _collect_run_visual_context(run_id: str | None) -> dict:
    """汇总当前运行的只读数值摘要，供视觉审图与离线确定性核查使用。"""
    if not run_id:
        return {}
    ctx: dict = {"run_id": run_id}
    ir_p = _ap._run_artifact_file(run_id, "ir.json")
    if ir_p is not None and ir_p.is_file():
        try:
            ir_obj = json.loads(ir_p.read_text(encoding="utf-8"))
            spaces = []
            for st in ir_obj.get("storeys") or []:
                if isinstance(st, dict):
                    spaces.extend(sp for sp in (st.get("spaces") or []) if isinstance(sp, dict))
            room = next((sp for sp in spaces if sp.get("luminaires")), spaces[0] if spaces else None)
            if isinstance(room, dict):
                ctx["room_name"] = str(room.get("name") or room.get("id") or "")
                if room.get("area_m2") is not None:
                    ctx["area_m2"] = room.get("area_m2")
                if room.get("ceil_h") is not None:
                    ctx["ceil_h"] = room.get("ceil_h")
                ctx["luminaire_count"] = len(room.get("luminaires") or [])
        except (OSError, ValueError):
            pass

    pe_p = _ap._run_artifact_file(run_id, "photometry_eval.json")
    if pe_p is not None and pe_p.is_file():
        try:
            pe = json.loads(pe_p.read_text(encoding="utf-8"))
            if isinstance(pe, dict):
                for src_k, dst_k in (
                    ("predicted_avg_lx", "predicted_avg_lx"),
                    ("avg_lx", "predicted_avg_lx"),
                    ("predicted_u0", "predicted_u0"),
                    ("u0", "predicted_u0"),
                    ("predicted_lpd_w_m2", "predicted_lpd_w_m2"),
                    ("lpd_w_m2", "predicted_lpd_w_m2"),
                    ("target_lx", "target_lux"),
                ):
                    if dst_k not in ctx and pe.get(src_k) is not None:
                        ctx[dst_k] = pe.get(src_k)
        except (OSError, ValueError):
            pass
    return ctx


def _ai_vision_review(b: dict) -> tuple[int, dict]:
    """POST /api/ai/vision_review — 多模态视觉审图（SVG 产物光栅化 / 上传图或 PDF / 多轮追问）。"""
    _ap.core._ensure_optiflow_summary()
    from optiflow.vision_review import review_lighting_visual

    rid = str(b.get("run_id") or "").strip() or None
    artifact_key = str(b.get("artifact") or "").strip().lower()
    raw_b64 = str(b.get("file_base64") or b.get("image_base64") or "").strip()
    prev_id = str(b.get("previous_interaction_id") or "").strip() or None
    question = str(b.get("question") or b.get("prompt") or "").strip()
    filename = str(b.get("filename") or "").strip()

    attachments: list[dict] = []
    source_label = ""

    if raw_b64:
        mime = str(b.get("mime_type") or "").strip().lower()
        if raw_b64.startswith("data:") and "," in raw_b64:
            header, raw_b64 = raw_b64.split(",", 1)
            if not mime and ";" in header:
                mime = header[5:].split(";", 1)[0].strip().lower()
        if mime not in _VISION_ALLOWED_MIMES:
            return 400, _ap._fail(
                "unsupported_mime_type",
                f"不支持的文件类型：{mime or '未知'}（仅支持 PNG / JPEG / WebP / PDF）",
            )
        try:
            decoded = base64.b64decode(raw_b64, validate=True)
        except Exception:  # noqa: BLE001
            return 400, _ap._fail("invalid_base64", "上传内容不是有效的 Base64 编码")
        if len(decoded) > _VISION_MAX_BYTES:
            return 400, _ap._fail("file_too_large", "上传文件超过 10 MB 限制，请压缩后重试")
        att_type = "document" if mime == "application/pdf" else "image"
        attachments.append(
            {
                "type": att_type,
                "mime_type": mime,
                "data_b64": base64.b64encode(decoded).decode("ascii"),
            }
        )
        source_label = filename or ("PDF 报表/文档" if att_type == "document" else "上传图像")
    elif artifact_key:
        if artifact_key not in _VISION_ARTIFACTS:
            return 400, _ap._fail("unknown_artifact", f"未知审图产物：{artifact_key}")
        svg_name, lbl = _VISION_ARTIFACTS[artifact_key]
        svg_path = _ap._run_artifact_file(rid, svg_name) if rid else None
        if svg_path is None or not svg_path.is_file():
            fb_rid, fb_path = _resolve_latest_svg_artifact(svg_name)
            if fb_path is not None and fb_path.is_file():
                rid = rid or fb_rid
                svg_path = fb_path
        if svg_path is not None and svg_path.is_file():
            try:
                png_b64 = _rasterize_svg_to_png_b64(svg_path)
            except Exception as exc:  # noqa: BLE001
                return 500, _ap._fail("svg_rasterize_failed", f"SVG 光栅化失败：{exc}")
            attachments.append({"type": "image", "mime_type": "image/png", "data_b64": png_b64})
            source_label = lbl
        elif question:
            source_label = f"纯文本问答（未找到 {svg_name}）"
        else:
            return 400, _ap._fail("missing_artifact", f"当前运行尚未生成 {svg_name}，请先在工作台生成该图或直接输入问题")
    elif prev_id:
        source_label = "多轮追问"
    elif question:
        source_label = "纯文本问答"
    else:
        return 400, _ap._fail(
            "missing_visual_input",
            "请选择当前运行图纸产物、上传本地图像/PDF，或直接输入问题 / previous_interaction_id",
        )

    run_context = _collect_run_visual_context(rid)
    cur_state = dict(b.get("current_state") or {})
    if "criteria" not in cur_state:
        rules, _ = _ap.criteria_mod.effective(_ap.WORK)
        cur_state["criteria"] = {k: (v.get("value") if isinstance(v, dict) else v) for k, v in rules.items()}
    if cur_state.get("target_lux") is not None and "target_lux" not in run_context:
        run_context["target_lux"] = cur_state["target_lux"]

    res = review_lighting_visual(
        attachments,
        question=question,
        source_label=source_label,
        run_context=run_context,
        current_state=cur_state,
        previous_interaction_id=prev_id,
        llm_config=_load_raw_ai_cfg(),
    )
    if rid:
        res["run_id"] = rid
    return 200, res


def _pick_best_run_svg(rid: str | None, preference: str = "auto") -> tuple[str | None, str, Path | None]:
    """按偏好解析可附带的运行图（auto 优先 isolux_predicted.svg，其次 overlay.svg）。"""
    pref = (preference or "auto").strip().lower()
    if pref == "none":
        return rid, "", None
    candidates = ("isolux", "overlay") if pref == "auto" else (pref,)
    for key in candidates:
        if key not in _VISION_ARTIFACTS:
            continue
        svg_name, lbl = _VISION_ARTIFACTS[key]
        if rid:
            p = _ap._run_artifact_file(rid, svg_name)
            if p is not None and p.is_file():
                return rid, lbl, p
        fb_rid, fb_path = _resolve_latest_svg_artifact(svg_name)
        if fb_path is not None and fb_path.is_file():
            return (rid or fb_rid), lbl, fb_path
    return rid, "", None


def _decode_vision_upload(b: dict) -> tuple[dict | None, str, tuple[int, dict] | None]:
    """解析可选的上传图片 / PDF Base64，成功返回 (attachment, label, None)。"""
    raw_b64 = str(b.get("file_base64") or b.get("image_base64") or "").strip()
    if not raw_b64:
        return None, "", None
    mime = str(b.get("mime_type") or "").strip().lower()
    if raw_b64.startswith("data:") and "," in raw_b64:
        header, raw_b64 = raw_b64.split(",", 1)
        if not mime and ";" in header:
            mime = header[5:].split(";", 1)[0].strip().lower()
    if mime not in _VISION_ALLOWED_MIMES:
        return None, "", (400, _ap._fail(
            "unsupported_mime_type",
            f"不支持的文件类型：{mime or '未知'}（仅支持 PNG / JPEG / WebP / PDF）",
        ))
    try:
        decoded = base64.b64decode(raw_b64, validate=True)
    except Exception:  # noqa: BLE001
        return None, "", (400, _ap._fail("invalid_base64", "上传内容不是有效的 Base64 编码"))
    if len(decoded) > _VISION_MAX_BYTES:
        return None, "", (400, _ap._fail("file_too_large", "上传文件超过 10 MB 限制，请压缩后重试"))
    att_type = "document" if mime == "application/pdf" else "image"
    filename = str(b.get("filename") or "").strip()
    label = filename or ("PDF 报表/文档" if att_type == "document" else "上传图像")
    return {"type": att_type, "mime_type": mime, "data_b64": base64.b64encode(decoded).decode("ascii")}, label, None


def _ai_chat(b: dict) -> tuple[int, dict]:
    """POST /api/ai/chat — 极简统一对话入口（自动附上下文/国标/运行图，受控人审 diff）。"""
    _ap.core._ensure_optiflow_summary()
    from optiflow.assistant_chat import run_assistant_chat
    from optiflow.gb_rag import search_gb_clauses

    message = str(b.get("message") or b.get("text") or b.get("question") or "").strip()
    rid = str(b.get("run_id") or "").strip() or None
    prev_id = str(b.get("previous_interaction_id") or "").strip() or None
    attach_view = str(b.get("attach_view") or "auto").strip().lower()

    att, att_label, att_err = _decode_vision_upload(b)
    if att_err is not None:
        return att_err
    if not message and att is None:
        return 400, _ap._fail("missing_message", "先输入一句话，或上传一张图纸/照片/PDF")

    attachments: list[dict] = []
    if att is not None:
        attachments.append(att)
    elif attach_view != "none" and (not prev_id or attach_view != "auto"):
        picked_rid, picked_lbl, svg_path = _pick_best_run_svg(rid, attach_view)
        if svg_path is not None and svg_path.is_file():
            try:
                png_b64 = _rasterize_svg_to_png_b64(svg_path)
            except Exception:  # noqa: BLE001
                png_b64 = ""
            if png_b64:
                rid = picked_rid
                att_label = picked_lbl
                attachments.append({"type": "image", "mime_type": "image/png", "data_b64": png_b64})

    run_context = _collect_run_visual_context(rid)
    cur_state = dict(b.get("current_state") or {})
    if "criteria" not in cur_state:
        rules, _ = _ap.criteria_mod.effective(_ap.WORK)
        cur_state["criteria"] = {k: (v.get("value") if isinstance(v, dict) else v) for k, v in rules.items()}
    if cur_state.get("target_lux") is not None and "target_lux" not in run_context:
        run_context["target_lux"] = cur_state["target_lux"]

    gb_hits: list[dict] = []
    if message:
        try:
            lib_dir = Path(_ap.WORK) / "criteria_lib"
            gb_hits = list(search_gb_clauses(message, lib_dir=lib_dir, top_k=3).get("hits") or [])
        except Exception:  # noqa: BLE001
            gb_hits = []

    res = run_assistant_chat(
        message,
        attachments=attachments,
        run_context=run_context,
        current_state=cur_state,
        gb_hits=gb_hits,
        previous_interaction_id=prev_id,
        llm_config=_load_raw_ai_cfg(),
    )
    if rid:
        res["run_id"] = rid
    res["attached_label"] = att_label
    return 200, res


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
