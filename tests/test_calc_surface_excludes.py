# -*- coding: utf-8 -*-
"""追加：平台排除口径的单一出口（2026-12-07 白板事件后）。

`calc_surface_excludes()` 把「柜/架」与「不作桌面量测的构件（白板）」并成一张表，
理由逐条可读。dc 侧只执行，不自立判断；壳侧不给就默认用它。
"""
from __future__ import annotations

import os
import sys

import pytest

_OPTIFLOW_SRC = os.path.join(os.environ.get("GUANGSHU_OPTIFLOW", ""), "src")
if os.environ.get("GUANGSHU_OPTIFLOW") and _OPTIFLOW_SRC not in sys.path:
    sys.path.insert(0, _OPTIFLOW_SRC)

pytestmark = pytest.mark.skipif(
    not os.environ.get("GUANGSHU_OPTIFLOW"),
    reason="需要 GUANGSHU_OPTIFLOW 指向平台仓",
)


def test_calc_surface_excludes_has_reasons_for_every_id() -> None:
    from optiflow.plan_summary import (
        EXCLUDED_LINEARC, NON_DESK_LINEARC, calc_surface_excludes,
    )

    table = calc_surface_excludes()
    assert set(table) == set(EXCLUDED_LINEARC) | set(NON_DESK_LINEARC)
    for k, v in table.items():
        assert v and v != "excluded", f"{k} 的理由不能是空的或占位"
    assert "白板" in table["039"]


def test_whiteboard_is_not_in_the_cabinet_list() -> None:
    """白板不是柜/架：混进去会让「排除 9 件柜/架」这句话变成假话。"""
    from optiflow.plan_summary import EXCLUDED_LINEARC

    assert "039" not in EXCLUDED_LINEARC


def test_furniture_adoption_unchanged_by_non_desk_marking() -> None:
    """「家具采用 13」不该因为白板归到非桌面就变成 12。

    两个数回答的是两个问题：采用几件家具（13 = 12 桌 + 1 白板）、
    要建几个桌面计算面（12）。按 _scoped_excludes 门禁，仅 208 主房 bbox 启用排除名单。
    """
    from optiflow.plan_summary import _furniture_block

    furn = [{"name": f"家具_LINEARC_{i:03d}_X", "polygon": [[0, 0], [1, 1]]}
            for i in (1, 22, 26, 39)]
    room_208 = {"name": "房间_208", "polygon": [[0, 0], [11.9, 0], [11.9, 8.78], [0, 8.78]]}
    block = _furniture_block([room_208, *furn])
    assert block["count"] == 4
    assert block["excluded"] == 1      # 208 房下：只有 001 是柜/架
    assert block["adopted"] == 3       # 039 白板仍算「采用」

    # 非 208 房不套用 208 手工排除名单（指纹门禁）
    block_other = _furniture_block(furn)
    assert block_other["count"] == 4
    assert block_other["excluded"] == 0
    assert block_other["adopted"] == 4
