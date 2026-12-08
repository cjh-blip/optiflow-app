# -*- coding: utf-8 -*-
"""壳侧「计算点」动作：登记、入参守卫、口径透传。

为什么单独钉：
1. 这个动作是异形桌（4 块 L 模块拼成、中间有实体隔板）的合规入口——精确建面不可行
   （多边形顶点只读、按 bbox 建矩形面每块多盖 41%），改成一块一个点、只判该点照度。
2. 回执必须带 `judged` / `uniformity`：下游不该猜这一行是 E 还是 Ē/U₀。
3. 「哪几件不建」的口径在平台仓，壳只透传，不自己再拍一次。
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


def _modules():
    """208 那张十字桌的四块 L 模块（bbox + 一条 L 形多边形）。"""
    l_shape = [[0, 0], [1.4, 0], [1.4, 0.55], [0.55, 0.55], [0.55, 1.4], [0, 1.4], [0, 0]]
    return [
        {"id": "LINEARC_054_E15_3FF3", "bbox": [0.24, 0.67, 1.64, 2.07],
         "polygon": l_shape, "height_m": 0.75},
        {"id": "LINEARC_031_E15_3F18", "bbox": [1.64, 0.67, 3.04, 2.07],
         "polygon": l_shape, "height_m": 0.75},
    ]


def test_calc_points_is_registered(app_real) -> None:
    from optiflow.commands import COMMANDS

    assert "dialux.real.calc_points" in COMMANDS
    spec = COMMANDS["dialux.real.calc_points"].spec()
    names = [p["name"] for p in spec["params"]]
    assert names == ["furniture", "points", "exclude_ids", "workplane_m", "save"]


def test_receipt_carries_the_judgement_kind(app_real, monkeypatch) -> None:
    """点只出 E、不出 U₀：这两个字段必须原样回到壳侧回执里。"""
    def fake_run(action, params):
        assert action == "calc_points"
        return {"ok": True, "data": {"steps": 9, "requested": 4, "created": 4,
                                     "failed": 0, "skipped": [], "save": True,
                                     "judged": "illuminance_at_point", "uniformity": False,
                                     "points": [{"name": "a", "x": 1.0, "y": 2.0, "z": 0.75}]}}

    monkeypatch.setattr(app_real, "_run", fake_run)
    out = app_real._cmd_calc_points(furniture=_modules(), exclude_ids=["039"], save=True)

    assert out["created"] == 4 and out["state"]["created"] == 4
    assert out["judged"] == "illuminance_at_point"
    assert out["uniformity"] is False


def test_forwards_exclude_map_with_reasons(app_real, monkeypatch) -> None:
    seen: dict = {}

    def fake_run(action, params):
        seen["params"] = params
        return {"ok": True, "data": {"requested": 1, "created": 1, "failed": 0,
                                     "skipped": [], "save": True}}

    monkeypatch.setattr(app_real, "_run", fake_run)
    app_real._cmd_calc_points(furniture=_modules(),
                              exclude_ids={"039": "白板（不测照度）"})
    assert seen["params"]["exclude_ids"] == {"039": "白板（不测照度）"}
    assert len(seen["params"]["furniture"]) == 2


def test_refuses_when_both_inputs_missing(app_real) -> None:
    with pytest.raises(ValueError, match="furniture"):
        app_real._cmd_calc_points()


def test_refuses_record_without_polygon_or_bbox(app_real, monkeypatch) -> None:
    """既没多边形也没 bbox 不许猜：猜出来的点会落在房外或柜子里。"""
    called = {"n": 0}

    def fake_run(action, params):
        called["n"] += 1
        return {"ok": True, "data": {}}

    monkeypatch.setattr(app_real, "_run", fake_run)
    with pytest.raises(ValueError, match="polygon"):
        app_real._cmd_calc_points(furniture=[{"id": "x", "height_m": 0.75}])
    assert called["n"] == 0


def test_points_path_bypasses_furniture(app_real, monkeypatch) -> None:
    seen: dict = {}

    def fake_run(action, params):
        seen["params"] = params
        return {"ok": True, "data": {"requested": 1, "created": 1, "failed": 0,
                                     "skipped": [], "save": False}}

    monkeypatch.setattr(app_real, "_run", fake_run)
    out = app_real._cmd_calc_points(
        points=[{"name": "T", "x": 1.0, "y": 2.0, "z": 0.75}], save=False)
    assert "furniture" not in seen["params"]
    assert seen["params"]["points"][0]["name"] == "T"
    assert out["created"] == 1
