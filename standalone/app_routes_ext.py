# -*- coding: utf-8 -*-
"""HTTP 扩展 GET / POST 路由分发（保持 app_http.py <= 800 行）。"""
from __future__ import annotations

import app_collab
import app_meta
import app_room3d
from app_ctx import _ap


def dispatch_get(handler) -> bool:
    """扩展 GET 路由，命中返回 True，未命中返回 False。"""
    if app_collab.dispatch_get(handler):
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
    path = handler.path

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
