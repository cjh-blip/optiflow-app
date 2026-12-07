# -*- coding: utf-8 -*-
"""壳侧「每桌一面」动作：登记、入参守卫、口径透传。

为什么单独钉：
1. 这个动作把「图纸里几张桌、每张多大」变成计算面，是 U₀ 按桌面判定的前置；
   没登记的话 send()/按钮永远「未注册动作」。
2. 「哪几件不算桌子」的口径在平台仓（EXCLUDED_LINEARC），壳只透传。
   壳自己再拍一次，两边就会悄悄分叉。
3. bbox 缺了不能猜——猜出来的面会落在房外或盖住整间房，而结果面板照样出数。
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"

pytestmark = pytest.mark.skipif(
    not os.environ.get("GUANGSHU_OPTIFLOW"),
    reason="需要 GUANGSHU_OPTIFLOW 指向平台仓（import optiflow）",
)


@pytest.fixture(scope="module")
def app_real():
    optiflow_src = os.path.join(os.environ["GUANGSHU_OPTIFLOW"], "src")
    if optiflow_src in sys.path:
        sys.path.remove(optiflow_src)
    sys.path.insert(0, optiflow_src)
    if str(STANDALONE) in sys.path:
        sys.path.remove(str(STANDALONE))
    sys.path.insert(0, str(STANDALONE))
    return importlib.import_module("app_real")


def _furniture():
    return [
        {"id": "LINEARC_022_E6_3CD9", "bbox": [3.9, 4.65, 9.2, 6.95],
         "height_m": 0.75, "rotation": 0.0},
        {"id": "LINEARC_028_E4_400A", "bbox": [4.84, 1.855, 6.24, 2.605],
         "height_m": 0.75, "rotation": 0.0},
    ]


def test_calc_surfaces_is_registered(app_real) -> None:
    from optiflow.commands import COMMANDS

    assert "dialux.real.calc_surfaces" in COMMANDS
    spec = COMMANDS["dialux.real.calc_surfaces"].spec()
    names = [p["name"] for p in spec["params"]]
    assert names == ["furniture", "surfaces", "exclude_ids", "workplane_m", "save"]


def test_forwards_furniture_and_exclude_ids(app_real, monkeypatch) -> None:
    """口径必须原样透传到 dc：壳自己筛一遍就会和平台分叉。"""
    seen: dict = {}

    def fake_run(action, params):
        seen["action"] = action
        seen["params"] = params
        return {"ok": True, "data": {"steps": 4, "requested": 2, "created": 2,
                                     "failed": 0, "skipped": [], "save": True,
                                     "surfaces": [{"name": "a"}]}}

    monkeypatch.setattr(app_real, "_run", fake_run)
    out = app_real._cmd_calc_surfaces(
        furniture=_furniture(), exclude_ids=["016", "021"], save=True)

    assert seen["action"] == "calc_surfaces"
    assert len(seen["params"]["furniture"]) == 2
    # 排除理由会随 id 一起下去：只给 id 时补“调用方排除”，分不清柜/架与白板
    assert set(seen["params"]["exclude_ids"]) == {"016", "021"}
    assert seen["params"]["save"] is True
    assert out["created"] == 2 and out["state"]["created"] == 2


def test_refuses_when_both_inputs_missing(app_real) -> None:
    with pytest.raises(ValueError, match="furniture"):
        app_real._cmd_calc_surfaces()


def test_refuses_furniture_without_bbox_before_calling_dc(app_real, monkeypatch) -> None:
    """缺 bbox 不许猜：猜出来的面照样能算，只是算的不是那张桌子。"""
    called = {"n": 0}

    def fake_run(action, params):
        called["n"] += 1
        return {"ok": True, "data": {}}

    monkeypatch.setattr(app_real, "_run", fake_run)
    with pytest.raises(ValueError, match="缺 bbox"):
        app_real._cmd_calc_surfaces(furniture=[{"id": "x", "height_m": 0.75}])
    assert called["n"] == 0


def test_surfaces_path_bypasses_furniture(app_real, monkeypatch) -> None:
    seen: dict = {}

    def fake_run(action, params):
        seen["params"] = params
        return {"ok": True, "data": {"requested": 1, "created": 1, "failed": 0,
                                     "skipped": [], "save": False}}

    monkeypatch.setattr(app_real, "_run", fake_run)
    out = app_real._cmd_calc_surfaces(
        surfaces=[{"name": "T", "x": 1, "y": 2, "z": 0.75, "sx": 1.4, "sy": 0.75}],
        save=False)
    assert "furniture" not in seen["params"]
    assert seen["params"]["surfaces"][0]["name"] == "T"
    assert out["created"] == 1
