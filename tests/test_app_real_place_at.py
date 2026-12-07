# -*- coding: utf-8 -*-
"""壳侧坐标落灯的两个动作：登记、入参守卫、回执口径。

这三条都来自 2026-11-26 的实际缺口：
① 动作没登记 → send() 的图纸灯位分支永远"未注册动作"；
② 缺 z 却照落 → 整片灯位偏高度，数量校验还看不出来；
③ 回执读错层级（去读 data，实际是平铺）→ 界面显示"落 0 盏"而其实落了。
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"

pytestmark = pytest.mark.skipif(
    not os.environ.get("GUANGSHU_OPTIFLOW"),
    reason="需要 GUANGSHU_OPTIFLOW 指向平台仓（import optiflow）",
)


@pytest.fixture(scope="module")
def app_real():
    # 顺序很关键：standalone 必须在 OptiFlow/src 之前。
    # 后者里面也有一个 core 包，插在前面会让 `import core` 解析错对象，
    # 连带把 tests/test_room_of.py 之类"直接 import core"的用例全带红。
    optiflow_src = os.path.join(os.environ["GUANGSHU_OPTIFLOW"], "src")
    if optiflow_src in sys.path:
        sys.path.remove(optiflow_src)
    sys.path.insert(0, optiflow_src)
    if str(STANDALONE) in sys.path:
        sys.path.remove(str(STANDALONE))
    sys.path.insert(0, str(STANDALONE))
    return importlib.import_module("app_real")


def test_both_actions_are_registered(app_real) -> None:
    """图纸灯位链路的两个动作必须在同一张注册表里，否则 send() 走不到。"""
    from optiflow.commands import COMMANDS

    assert "dialux.real.import_luminaire" in COMMANDS
    assert "dialux.real.place_luminaire_at" in COMMANDS

    spec = COMMANDS["dialux.real.place_luminaire_at"].spec()
    names = [p["name"] for p in spec["params"]]
    assert names == ["placements", "save", "evo"]


def test_place_at_refuses_missing_z_before_calling_dc(app_real, monkeypatch) -> None:
    """缺 z 必须在壳侧就拒绝：层高不能猜，且猜错时数量校验发现不了。"""
    called = {"n": 0}

    def fake_run(action, params):
        called["n"] += 1
        return {"data": {}}

    monkeypatch.setattr(app_real, "_run", fake_run)
    with pytest.raises(ValueError, match="缺 z"):
        app_real._cmd_place_luminaire_at(placements=[{"x": 1.0, "y": 2.0}])
    assert called["n"] == 0, "参数不合法时不该起 runner"


def test_place_at_refuses_empty_list(app_real) -> None:
    with pytest.raises(ValueError, match="非空清单"):
        app_real._cmd_place_luminaire_at(placements=[])


def test_place_at_surfaces_flat_receipt(app_real, monkeypatch) -> None:
    """回执是平铺的 placed/requested，动作层要原样露出来给上层读。

    以前 send() 去读 rec["data"]["placed"]，永远 None，于是"落了 28 盏"显示成 0。
    """
    monkeypatch.setattr(app_real, "_run", lambda a, p: {
        "ok": True,
        "data": {"steps": 7, "requested": 3, "placed": 3, "failed": 0, "save": True},
    })
    out = app_real._cmd_place_luminaire_at(
        placements=[{"x": 1.0, "y": 2.0, "z": 4.0}] * 3)
    assert out["placed"] == 3 and out["requested"] == 3
    assert out["failed"] == 0
    assert out["state"]["placed"] == 3


def test_import_luminaire_never_claims_verified(app_real, monkeypatch) -> None:
    """导入回执只能证明流程走完，不能声称型号可用。"""
    monkeypatch.setattr(app_real, "_run", lambda a, p: {
        "ok": True,
        "data": {"steps": 3, "ies": "x.ies", "prototype": "x", "note": "n"},
    })
    out = app_real._cmd_import_luminaire(ies="x.ies")
    assert out["verified"] is False
    assert out["prototype"] == "x"


def test_place_at_forwards_evo_so_rerun_is_idempotent(app_real, monkeypatch) -> None:
    """壳知道这次开的是哪个 .evo，必须带下去：不带，dc 只能照落，重跑就多一套灯。"""
    seen: dict = {}

    def fake_run(action, params):
        seen["action"] = action
        seen["params"] = params
        return {"ok": True, "data": {"steps": 4, "requested": 3, "placed": 0,
                                     "failed": 0, "already": 3, "deduped": True,
                                     "save": True}}

    monkeypatch.setattr(app_real, "_run", fake_run)
    out = app_real._cmd_place_luminaire_at(
        placements=[{"x": 1.0, "y": 2.0, "z": 4.0}], evo=r"D:\p\case.evo")

    assert seen["action"] == "place_luminaire_at"
    assert seen["params"]["evo"].endswith("case.evo")
    assert out["already"] == 3 and out["placed"] == 0
    assert out["state"]["already"] == 3


def test_place_at_without_evo_says_dedup_is_off(app_real, monkeypatch) -> None:
    """没 evo 时如实标 deduped=False，别让界面以为去过重。"""
    monkeypatch.setattr(app_real, "_run", lambda a, p: {
        "ok": True, "data": {"steps": 2, "requested": 1, "placed": 1,
                             "failed": 0, "already": 0, "save": True}})
    out = app_real._cmd_place_luminaire_at(
        placements=[{"x": 1.0, "y": 2.0, "z": 4.0}])
    assert out["deduped"] is False
    assert "evo" not in out["evidence"]["inputs"] or not out["evidence"]["inputs"]["evo"]
