# -*- coding: utf-8 -*-
"""core 全局状态访问代理。

拆分后各 core_* 子模块通过 ``_core.X`` 读取/调用 core 模块级符号与配置
（如 ``HERE`` / ``REPO`` / ``BUNDLE`` / ``_run`` / ``_ensure_optiflow_summary``），
保证测试里 ``monkeypatch.setattr(core, ...)`` 在子模块内同样生效。
"""
from __future__ import annotations

import sys
from typing import Any


def _core_mod():
    for name in ("core", "standalone.core"):
        mod = sys.modules.get(name)
        if mod is not None and hasattr(mod, "_CORE_MODULE_MARKER"):
            return mod
    return sys.modules.get("core") or sys.modules.get("standalone.core") or sys.modules[__name__]


class _CoreProxy:
    __slots__ = ()

    def __getattr__(self, name: str) -> Any:
        return getattr(_core_mod(), name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(_core_mod(), name, value)


_core = _CoreProxy()
