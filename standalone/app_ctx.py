# -*- coding: utf-8 -*-
"""app 全局状态访问代理。

拆分后各 app_* 模块通过 ``_ap.X`` 读写 app 模块的全局/可补丁符号，
保证测试里 ``monkeypatch.setattr(app, "X", ...)`` 在子模块内同样生效。
"""
from __future__ import annotations

import sys


def _app():
    for name in ("app", "standalone.app", "__main__"):
        mod = sys.modules.get(name)
        if mod is not None and hasattr(mod, "_APP_MODULE_MARKER"):
            return mod
    return sys.modules.get("app") or sys.modules.get("standalone.app") or sys.modules[__name__]


class _AppProxy:
    __slots__ = ()

    def __getattr__(self, name):
        return getattr(_app(), name)

    def __setattr__(self, name, value):
        setattr(_app(), name, value)


_ap = _AppProxy()
