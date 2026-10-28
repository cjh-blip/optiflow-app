# -*- coding: utf-8 -*-
"""主房判据（`core.room_of`）：先排除家具伪空间，再按面积优先。

钉的是「静默退化」这一类缺陷。只断言 id 或名字挡不住它——2026-10-28 实测过一次：
`from optiflow.plan_summary import polygon_area` 会 ImportError（该符号只在函数内局部导入，
模块顶层不导出），`except` 分支静默退回「顶点最多」，判据看起来改了、实际没生效。
所以这里必须断言**面积落在容器最大房间的量级**。

需要 GUANGSHU_OPTIFLOW 指向含 src/optiflow 的仓根（没有就 skip，不当绿灯）。
"""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"


def _resolve_platform() -> Path | None:
    """平台仓根（含 src/optiflow）：解析与守卫**共用这一套候选**。

    2026-10-28 Mac 侧实测教训：守卫只看目录存在、却不把目录塞进 sys.path，
    结果是「不 skip → 导不进来 → 走 except 退化 → 断言失败」，单跑红、全量绿。
    """
    cands = []
    env = os.environ.get("GUANGSHU_OPTIFLOW")
    if env:
        cands.append(Path(env))
    cands.append(HERE.parent / "dialux-compiler-received" / "optiflow")
    cands.append(STANDALONE / "optiflow_repo")
    for c in cands:
        if (c / "src" / "optiflow" / "__init__.py").exists():
            return c
    return None


_PLATFORM = _resolve_platform()

pytestmark = pytest.mark.skipif(
    _PLATFORM is None,
    reason="缺平台仓（GUANGSHU_OPTIFLOW 或 receipt 目录都没有含 src/optiflow 的仓根）",
)


@pytest.fixture(scope="module", autouse=True)
def _paths():
    """运行时才动 sys.path（不在模块级插，避免污染其他测试的 import）。

    壳目录必须排在平台 src 之前：平台仓 `src/` 下有个同名 `core` 包，
    一旦它排前面，`import core` 拿到的不是壳，`core.REPO` 直接 AttributeError。
    """
    added: list[str] = []
    src = str(_PLATFORM / "src")            # type: ignore[union-attr]
    shell = str(STANDALONE)
    for p in (src, shell):
        if p in sys.path:
            sys.path.remove(p)
        sys.path.insert(0, p)
        added.append(p)
    yield
    for p in added:
        if p in sys.path:
            sys.path.remove(p)


def _rect(w: float, h: float):
    return [[0.0, 0.0], [w, 0.0], [w, h], [0.0, h]]


def _circle(n: int, r: float):
    return [[r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n)] for i in range(n)]


def test_room_of_prefers_area_over_vertex_count():
    """16 m² / 4 点 vs 约 6 m² / 18 点：面积优先必须选前者。"""
    import core

    ir = {"storeys": [{"spaces": [
        {"id": "big", "name": "2F", "polygon": _rect(4.0, 4.0), "luminaires": []},
        {"id": "arc", "name": "LINEARC_000", "polygon": _circle(18, 1.4), "luminaires": []},
    ]}]}
    main = core.room_of(ir)
    assert main is not None and main["id"] == "big"

    from optiflow.geometry import polygon_area

    assert polygon_area(main["polygon"]) > 15.0


def test_room_of_skips_furniture_pseudo_spaces():
    import core

    ir = {"storeys": [{"spaces": [
        {"id": "r", "name": "2F", "polygon": _rect(4.0, 4.0), "luminaires": []},
        {"id": "INSERT_001_CHAIR", "name": "furniture_CHAIR",
         "polygon": _rect(1.2, 1.2), "luminaires": []},
        {"id": "x", "name": "家具_LINEARC_001", "polygon": _rect(2.0, 2.0), "luminaires": []},
    ]}]}
    assert core.room_of(ir)["id"] == "r"


def test_room_of_prefers_space_with_luminaires():
    import core

    ir = {"storeys": [{"spaces": [
        {"id": "big", "name": "2F", "polygon": _rect(4.0, 4.0), "luminaires": []},
        {"id": "lit", "name": "small", "polygon": _rect(2.0, 2.0),
         "luminaires": [{"kind": "point"}]},
    ]}]}
    assert core.room_of(ir)["id"] == "lit"
