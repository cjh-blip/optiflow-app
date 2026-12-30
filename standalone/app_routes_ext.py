# -*- coding: utf-8 -*-
"""HTTP 扩展 GET / POST 路由分发（保持 app_http.py <= 800 行）。"""
from __future__ import annotations

import uuid
from typing import Any

import app_agent
import app_collab
import app_meta
import app_room3d
from app_ctx import _ap

_PRESET_ORDER = ("magpie", "deepseek", "qwen", "openai", "gemini", "ollama", "custom")
_FALLBACK_LLM_PRESETS: dict[str, dict[str, Any]] = {
    "magpie": {"label": "Magpie 本地网关", "provider": "openai_compat", "base_url": "http://127.0.0.1:3425/v1", "model": "group/deepseek", "description": "本机 Magpie 统一模型路由网关，自动绕过系统代理", "needs_key": False},
    "deepseek": {"label": "DeepSeek 官方", "provider": "openai_compat", "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat", "description": "DeepSeek 官方 OpenAI 兼容接口，高性价比中文照明问答", "needs_key": True},
    "qwen": {"label": "通义千问 Qwen", "provider": "openai_compat", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-plus", "description": "阿里云百炼 DashScope 兼容接口，国标条文理解友好", "needs_key": True},
    "openai": {"label": "OpenAI 官方", "provider": "openai_compat", "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini", "description": "OpenAI 官方接口，支持文本规划与视觉审图", "needs_key": True},
    "gemini": {"label": "Google Gemini", "provider": "gemini", "base_url": "https://generativelanguage.googleapis.com", "model": "gemini-helium", "description": "Google Gemini Interactions API，原生支持图片与 PDF 审图", "needs_key": True},
    "ollama": {"label": "Ollama 本地离线", "provider": "openai_compat", "base_url": "http://127.0.0.1:11434/v1", "model": "qwen2.5:14b", "description": "本机 Ollama 私有部署，纯离线零外发", "needs_key": False},
    "custom": {"label": "自定义兼容网关", "provider": "openai_compat", "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini", "description": "任意 OpenAI 兼容端点，手动填写 Base URL 与模型名", "needs_key": True},
}


def _projects_with_counts(state: dict[str, Any]) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    try:
        for r in (_ap._workflow().list_runs() or []):
            rid = str(r.get("run_id") or "")
            if rid:
                pid = app_agent._run_project_id(_ap._run_artifact_dir(rid))
                counts[pid] = counts.get(pid, 0) + 1
    except Exception:  # noqa: BLE001
        pass
    return [{**p, "run_count": counts.get(p["id"], 0)} for p in state["projects"]]


def _agent_projects_get() -> tuple[int, dict[str, Any]]:
    st = app_agent._load_projects_state()
    return 200, {"ok": True, "active_project_id": st["active_project_id"], "projects": _projects_with_counts(st)}


def _agent_projects_post(b: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    action = str(b.get("action") or "").strip().lower()
    with app_agent._PROJECTS_LOCK:
        st = app_agent._load_projects_state()
        by_id = {p["id"]: p for p in st["projects"]}
        if action == "create":
            name = str(b.get("name") or "").strip()[:60]
            if not name:
                return 400, _ap._fail("missing_name", "请输入工程项目名称")
            proj = {"id": f"proj-{uuid.uuid4().hex[:8]}", "name": name, "created_at": app_agent._utc_now()}
            st["projects"].append(proj)
            st["active_project_id"] = proj["id"]
            app_agent._write_json(app_agent._projects_file(), st)
            return 200, {"ok": True, "project": {**proj, "run_count": 0}, "active_project_id": st["active_project_id"], "projects": _projects_with_counts(st)}
        if action == "select":
            pid = str(b.get("project_id") or "").strip()
            if pid not in by_id:
                return 404, _ap._fail("project_not_found", f"找不到工程：{pid}")
            st["active_project_id"] = pid
            app_agent._write_json(app_agent._projects_file(), st)
            return 200, {"ok": True, "active_project_id": pid, "projects": _projects_with_counts(st)}
        if action == "rename":
            pid = str(b.get("project_id") or "").strip()
            name = str(b.get("name") or "").strip()[:60]
            if not name:
                return 400, _ap._fail("missing_name", "请输入新的工程名称")
            if pid not in by_id:
                return 404, _ap._fail("project_not_found", f"找不到工程：{pid}")
            by_id[pid]["name"] = name
            app_agent._write_json(app_agent._projects_file(), st)
            return 200, {"ok": True, "project": by_id[pid], "active_project_id": st["active_project_id"], "projects": _projects_with_counts(st)}
        return 400, _ap._fail("invalid_action", f"不支持的工程操作：{action or '空'}")


def _ai_presets_get() -> tuple[int, dict[str, Any]]:
    raw_presets: dict[str, dict[str, Any]] = {}
    try:
        _ap.core._ensure_optiflow_summary()
        from optiflow.llm_client import LLM_PRESETS  # type: ignore[attr-defined]
        if isinstance(LLM_PRESETS, dict):
            raw_presets = {str(k): dict(v) for k, v in LLM_PRESETS.items() if isinstance(v, dict)}
        elif isinstance(LLM_PRESETS, list):
            raw_presets = {str(v.get("id")): dict(v) for v in LLM_PRESETS if isinstance(v, dict) and v.get("id")}
    except Exception:  # noqa: BLE001
        raw_presets = {}
    merged = {**_FALLBACK_LLM_PRESETS, **raw_presets}
    ordered = [k for k in _PRESET_ORDER if k in merged] + [k for k in merged if k not in _PRESET_ORDER]
    presets = []
    for k in ordered:
        fb = _FALLBACK_LLM_PRESETS.get(k, {})
        src = merged[k]
        presets.append({
            "id": k,
            "label": str(src.get("label") or fb.get("label") or k),
            "provider": str(src.get("provider") or fb.get("provider") or "openai_compat"),
            "base_url": str(src.get("base_url") if src.get("base_url") is not None else fb.get("base_url", "")),
            "model": str(src.get("model") or fb.get("model") or ""),
            "description": str(src.get("description") or fb.get("description") or ""),
            "needs_key": bool(
                src["needs_key"]
                if "needs_key" in src
                else (src["requires_api_key"] if "requires_api_key" in src else fb.get("needs_key", True))
            ),
        })
    return 200, {"ok": True, "presets": presets}


def dispatch_get(handler) -> bool:
    """扩展 GET 路由，命中返回 True，未命中返回 False。"""
    if app_collab.dispatch_get(handler):
        return True
    if app_agent.dispatch_get(handler):
        return True
    path = handler.path.split("?", 1)[0]
    query = app_meta._parse_query(handler.path)

    if path == "/room3d" or path.startswith("/room3d/"):
        return app_room3d.serve_static(handler)

    if path == "/api/room3d/scene":
        try:
            code, payload = app_room3d.room3d_scene_get(query)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("room3d_scene_failed", f"3D 场景读取失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/meta/assumptions":
        try:
            code, payload = app_meta.meta_assumptions_get(query)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("meta_assumptions_failed", f"假设审计失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/meta/explain":
        try:
            code, payload = app_meta.meta_explain_get(query)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("meta_explain_failed", f"可解释说明生成失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/meta/lessons":
        try:
            code, payload = app_meta.meta_lessons_get(query)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("meta_lessons_failed", f"读取经验账本失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/meta/gates":
        try:
            code, payload = app_meta.meta_gates_get(query)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("meta_gates_failed", f"读取决策门状态失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/meta/scene3d":
        try:
            code, payload = app_meta.meta_scene3d_get(query)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("meta_scene3d_failed", f"3D 轴测场景读取失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/agent/projects":
        try:
            code, payload = _agent_projects_get()
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("agent_projects_failed", f"读取工程列表失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/ai/presets":
        try:
            code, payload = _ai_presets_get()
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("ai_presets_failed", f"读取模型预设失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/ai/config":
        try:
            code, payload = _ap._ai_config_get()
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("ai_config_failed", f"读取模型配置失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/workspace/projects":
        try:
            code, payload = _ap._workspace_projects()
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("workspace_failed", f"读取项目工作区失败：{exc}"[-300:]), 500)
        return True

    return False


def dispatch_post(handler, b: dict) -> bool:
    """命中返回 True（已写响应），未命中返回 False 交给 app_http 继续匹配。"""
    if app_collab.dispatch_post(handler, b):
        return True
    if app_agent.dispatch_post(handler, b):
        return True
    path = handler.path.split("?", 1)[0]

    if path == "/api/agent/projects":
        try:
            code, payload = _agent_projects_post(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("agent_projects_failed", f"更新工程项目失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/room3d/save":
        try:
            code, payload = app_room3d.room3d_save_post(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("room3d_save_failed", f"3D 场景保存失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/handoff/export":
        try:
            code, payload = _ap._handoff_export(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("handoff_export_failed", f"交接包导出失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/handoff/ingest":
        try:
            code, payload = _ap._handoff_ingest(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("handoff_ingest_failed", f"外部成果入库失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/interior/merge":
        try:
            code, payload = _ap._interior_merge(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("interior_merge_failed", f"室内语境合并失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/photometry/evaluate":
        try:
            code, payload = _ap._photometry_evaluate(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("photometry_eval_failed", f"光度预估失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/photometry/dimming":
        try:
            code, payload = _ap._photometry_dimming(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("photometry_dimming_failed", f"DALI 调光优化失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/photometry/ugr_svg":
        try:
            code, payload = _ap._photometry_ugr_svg(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("photometry_ugr_failed", f"UGR 图表生成失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/compare":
        try:
            code, payload = _ap._compare_variants_http(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("compare_failed", f"方案对比失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/lamps/tune":
        try:
            code, payload = _ap._lamp_tune(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("lamp_tune_failed", f"单灯微调失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/ai/config":
        try:
            code, payload = _ap._ai_config_post(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("ai_config_failed", f"更新模型配置失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/ai/infer_purpose":
        try:
            code, payload = _ap._ai_infer_purpose(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("ai_purpose_failed", f"用途识别失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/ai/intent":
        try:
            code, payload = _ap._ai_intent(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("ai_intent_failed", f"对话改参解析失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/ai/gb_search":
        try:
            code, payload = _ap._ai_gb_search(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("ai_gb_search_failed", f"国标检索失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/ai/deep_optimize":
        try:
            code, payload = _ap._ai_deep_optimize(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("ai_deep_opt_failed", f"AI 深度优化失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/ai/chat":
        try:
            code, payload = _ap._ai_chat(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("ai_chat_failed", f"AI 对话失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/ai/vision_review":
        try:
            code, payload = _ap._ai_vision_review(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("ai_vision_failed", f"视觉审图失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/workspace/archive":
        try:
            code, payload = _ap._workspace_archive(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("workspace_archive_failed", f"归档状态更新失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/meta/assumptions":
        try:
            code, payload = app_meta.meta_assumptions_post(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("meta_assumptions_failed", f"假设审计失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/meta/what_if":
        try:
            code, payload = app_meta.meta_what_if_post(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("meta_what_if_failed", f"What-If 敏感性扫描失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/meta/strategy":
        try:
            code, payload = app_meta.meta_strategy_post(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("meta_strategy_failed", f"元策略调度失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/meta/diagnose":
        try:
            code, payload = app_meta.meta_diagnose_post(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("meta_diagnose_failed", f"物理归因诊断失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/meta/self_correct":
        try:
            code, payload = app_meta.meta_self_correct_post(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("meta_self_correct_failed", f"有界自纠偏失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/meta/lessons":
        try:
            code, payload = app_meta.meta_lessons_post(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("meta_lessons_failed", f"更新经验账本失败：{exc}"[-300:]), 500)
        return True

    if path == "/api/meta/gate_decide":
        try:
            code, payload = app_meta.meta_gate_decide_post(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("meta_gate_decide_failed", f"决策门记录失败：{exc}"[-300:]), 500)
        return True

    return False


def dispatch_delete(handler, b: dict | None = None) -> bool:
    """扩展 DELETE 路由（供直接调用及 app_http 未来接线）。"""
    path = handler.path.split("?", 1)[0]
    query = app_meta._parse_query(handler.path)
    if path == "/api/meta/lessons":
        try:
            code, payload = app_meta.meta_lessons_delete(query, b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("meta_lessons_failed", f"删除经验条目失败：{exc}"[-300:]), 500)
        return True
    return False
