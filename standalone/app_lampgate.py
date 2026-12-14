# -*- coding: utf-8 -*-
"""在线灯具网关（optiflow.lampgate）的壳侧薄接线：检索 / 取件 / 校验。

三件事都只做「拆 body → 转调 → 原样回执」，不在壳里重算任何口径：
- ``search``：把前端筛选参数翻成 ``lampgate.search_lamps`` 的关键字参数；
- ``fetch``：把单件/批量取件参数转给 ``lampgate.fetch_lamps``（白名单/预算/魔术头都在平台层）；
- ``verify``：有 ``item_id`` 且没有本地 IES 时走网关缓存校验，否则退回本地指纹核对。

依赖方向 app → 平台 ✓：``lampgate`` 延迟到调用时才 import（``core._ensure_optiflow_summary()``
先把平台仓 src 挂进 sys.path），导入本模块本身不触发平台加载。
"""
from __future__ import annotations

from typing import Any, Callable, Dict


def _import_core():
    """按两种导入形态拿到 ``core``：``app_lampgate`` 或 ``standalone.app_lampgate``。"""
    try:
        import core  # 常规：standalone 目录已在 sys.path（app.py / 测试都这么起）
        return core
    except ModuleNotFoundError:
        import importlib

        return importlib.import_module("standalone.core")


def _import_lampgate():
    """确保平台仓可导入后，返回 ``optiflow.lampgate`` 模块。"""
    _import_core()._ensure_optiflow_summary()
    import optiflow.lampgate as lampgate

    return lampgate


def _forwarded(body: Dict[str, Any], keys: tuple) -> Dict[str, Any]:
    """只透传「显式给了」的可选参数，避免把 None 当成真实约束传下去。"""
    return {k: body[k] for k in keys if body.get(k) is not None}


def search(body: dict) -> dict:
    """检索灯具：本地灯库 / 在线 ieslibrary / Exa（Exa 未配置时平台层会回 source_unconfigured）。"""
    lampgate = _import_lampgate()
    source = str(body.get("source") or "local").strip()
    q = str(body.get("q") or "")
    kind = str(body.get("kind") or "")
    cct_k = body.get("cct_k")
    max_power_w = body.get("max_power_w")
    if max_power_w is None:
        max_power_w = body.get("max_power")
    min_flux_lm = body.get("min_flux_lm")
    if min_flux_lm is None:
        min_flux_lm = body.get("min_flux")
    limit = body.get("limit") if body.get("limit") is not None else 20
    kwargs = _forwarded(body, ("library_path", "cache_dir", "api_key", "allowed_hosts", "timeout"))
    return lampgate.search_lamps(
        source=source,
        q=q,
        kind=kind,
        cct_k=cct_k,
        max_power_w=max_power_w,
        min_flux_lm=min_flux_lm,
        limit=limit,
        **kwargs,
    )


def fetch(body: dict) -> dict:
    """按需取件：单件（item_id / source_url）或批量 items（≤ 3 件）。"""
    lampgate = _import_lampgate()
    kwargs = _forwarded(body, ("source", "timeout"))
    return lampgate.fetch_lamps(
        item_id=body.get("item_id"),
        source_url=body.get("source_url"),
        items=body.get("items"),
        cache_dir=body.get("cache_dir"),
        allowed_hosts=body.get("allowed_hosts"),
        **kwargs,
    )


def verify(body: dict, local_verify_fn: Callable[[str, str], Dict[str, Any]]) -> dict:
    """身份校验：网关条目按 item_id 查缓存，本地条目按 ies_path 核指纹。"""
    lampgate = _import_lampgate()
    if body.get("item_id") and not (body.get("ies_path") or body.get("ies")):
        return lampgate.verify_gateway_item(
            item_id=str(body["item_id"]),
            ies_sha256=(body.get("ies_sha256") or None),
            cache_dir=(body.get("cache_dir") or None),
        )
    return local_verify_fn(
        body.get("ies_path") or body.get("ies") or "",
        body.get("ies_sha256") or "",
    )
