# -*- coding: utf-8 -*-
"""选灯与送灯编排：面积 × 目标照度 ÷ 单灯光通 估数量，送灯只走既有 real.* 链。

钉四件事：① 推荐灯具必带存在的 ies_path；② 数量估算可复算（12 m² × 300 lx ÷ 3600 lm = 1）；
③ 送灯只调 `dialux.real.place_luminaires`，不新写驱动；④ 灯库缺失给人话。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
SAMPLE_IR = FIXTURES / "mini_ir.json"
SAMPLE_LIB = FIXTURES / "lamp_lib.json"


@pytest.fixture(scope="module")
def lamp_pick():
    if str(STANDALONE) not in sys.path:
        sys.path.insert(0, str(STANDALONE))
    import lamp_pick as mod
    return mod


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("GUANGSHU_LAMP_LIB", str(SAMPLE_LIB))


def test_pick_returns_luminaires_with_ies(lamp_pick, env):
    out = lamp_pick.pick(ir_path=str(SAMPLE_IR), criteria={"E_avg": 300})
    assert out["ok"] is True
    assert out["luminaires"]
    assert all(item["ies_path"] and Path(item["ies_path"]).exists()
               for item in out["luminaires"])
    first = out["luminaires"][0]
    assert first["flux"] == 3600
    assert first["count"] == 1                     # ceil(12 × 300 ÷ 3600)
    assert first["target_lux"] == 300
    assert abs(first["room_area_m2"] - 12.0) < 1e-6


def test_pick_without_library_gives_human_error(lamp_pick, monkeypatch, tmp_path):
    monkeypatch.setenv("GUANGSHU_LAMP_LIB", str(tmp_path / "没有灯库.json"))
    out = lamp_pick.pick(ir_path=str(SAMPLE_IR), criteria={"E_avg": 300})
    assert out["ok"] is False
    assert "灯库" in out["error"]


def test_send_uses_real_chain(lamp_pick, env, monkeypatch, tmp_path):
    picked = lamp_pick.pick(ir_path=str(SAMPLE_IR), criteria={"E_avg": 300})
    pick_path = tmp_path / "pick.json"
    pick_path.write_text(json.dumps(picked, ensure_ascii=False), encoding="utf-8")

    called = {}

    def fake_call(action, params):
        called["a"] = action
        return {"ok": True, "steps": []}

    monkeypatch.setattr(lamp_pick, "_call_real", fake_call)
    out = lamp_pick.send(str(pick_path))
    assert out["ok"] is True
    assert called["a"].startswith("dialux.real.")
