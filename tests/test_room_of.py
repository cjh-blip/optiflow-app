# -*- coding: utf-8 -*-
"""主房判据（`core.room_of`）：先排除家具伪空间，再按面积优先。

钉的是「静默退化」这一类缺陷。只断言 id 或名字挡不住它——2026-10-28 实测过一次：
`from optiflow.plan_summary import polygon_area` 会 ImportError（该符号只在函数内局部导入，
模块顶层不导出），`except` 分支静默退回「顶点最多」，判据看起来改了、实际没生效。
所以这里必须断言**面积落在容器最大房间的量级**。

需要平台仓可导入（没有就 skip，不当绿灯）。

2026-10-28 Mac 侧补记：旧版守卫只看「兄弟目录存在」，却**没把那个目录塞进 sys.path**，
所以在 Mac 拆分仓（平台仓在 `projects/<收编目录>/optiflow`）里：单跑红、全量跑绿 ——
绿是别的测试先把包塞进 sys.path 碰上的，不是它自己验到的。现在解析与守卫共用一套候选。
"""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"


def _platform_root() -> Path | None:
    """与 `standalone/core._platform_candidates` 同口径：env → 同级 → 兄弟目录一层。"""
    cands = []
    env = os.environ.get("GUANGSHU_OPTIFLOW")
    if env:
        cands.append(Path(env))
    cands.append(HERE.parent / "optiflow")
    try:
        cands.extend(sorted(HERE.parent.glob("*/optiflow")))
    except OSError:
        pass
    for c in cands:
        if (c / "src" / "optiflow").is_dir():
            return c
    return None


_ROOT = _platform_root()
if _ROOT is None:
    pytest.skip("缺平台仓（设 GUANGSHU_OPTIFLOW 指向含 src/optiflow 的仓根）",
                allow_module_level=True)


@pytest.fixture(autouse=True)
def _paths():
    """**运行时**才改 sys.path，且壳目录必须排最前。

    两个坑，都是 2026-10-28 在 Mac 上踩出来的：
    ① 模块级插 path 会比测试更早生效（收集阶段），污染其他测试；
    ② 平台 `src/` 下有个 **同名 `core` 包**，一旦它排在壳目录前面，`import core`
       就拿到平台那个空壳，`core.REPO` 直接 AttributeError（test_cancel_chain 里栽过）。
       所以先插平台 src，再把壳目录强行提到最前，不靠「已在 path 就跳过」。
    """
    src = str(_ROOT / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    shell = str(STANDALONE)
    while shell in sys.path:
        sys.path.remove(shell)
    sys.path.insert(0, shell)
    yield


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
