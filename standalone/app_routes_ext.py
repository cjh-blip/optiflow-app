# -*- coding: utf-8 -*-
"""HTTP 扩展 POST 路由分发（保持 app_http.py <= 800 行）。"""
from __future__ import annotations

from app_ctx import _ap


def dispatch_post(handler, b: dict) -> bool:
    """命中返回 True（已写响应），未命中返回 False 交给 app_http 继续匹配。"""
    path = handler.path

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

    return False
