# -*- coding: utf-8 -*-
"""选灯与送灯编排：图纸灯位优先，没图纸才做面积 fallback。

钉五件事：① 推荐灯具必带存在的 ies_path；② 无图纸时数量可复算
（12 m² × 300 lx ÷ 3600 lm = 1）；③ 有图纸灯位时 N 取 IR 数量，
不参与面积反算，且目标照度变化不改 N；④ 图纸灯位不能走自动排布；
⑤ 灯库缺失给人话。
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


def test_pick_external_layout_uses_drawing_count(lamp_pick, env, tmp_path):
    """图纸有灯位时 N 直接取 IR，不用面积反算；目标照度只影响选型判据。"""
    ir = {
        "storeys": [{"spaces": [{
            "id": "R1", "name": "R1",
            "polygon": [[0, 0], [3, 0], [3, 4], [0, 4]],
            "luminaires": [
                {"kind": "point", "x": 0.5, "y": 0.5, "z": 2.8},
                {"kind": "point", "x": 2.5, "y": 0.5, "z": 2.8},
                {"kind": "point", "x": 0.5, "y": 3.5, "z": 2.8},
                {"kind": "point", "x": 2.5, "y": 3.5, "z": 2.8},
                {"kind": "linear", "x": 1.5, "y": 2.0, "z": 2.8},
            ],
        }]}],
    }
    ir_path = tmp_path / "given_ir.json"
    ir_path.write_text(json.dumps(ir), encoding="utf-8")

    low = lamp_pick.pick(ir_path=str(ir_path), criteria={"E_avg": 300})
    high = lamp_pick.pick(ir_path=str(ir_path), criteria={"E_avg": 500})
    assert low["ok"] and high["ok"]
    a, b = low["luminaires"][0], high["luminaires"][0]
    assert a["count"] == 5 and b["count"] == 5
    assert a["layout_source"] == "external"
    assert a["count_source"] == "drawing"
    assert len(a["placements"]) == 5
    assert a["placements"][0]["x"] == 0.5


def test_send_routes_external_layout_to_coordinate_placement(lamp_pick, env,
                                                             monkeypatch, tmp_path):
    """图纸灯位必须走「导入型号 → 按坐标落位」，绝不能进自动排布。

    2026-11-26 之前这里是"拒绝并提示走 STF 占位 + 替换配光"，
    但两条路都已被实测证伪（STF 载不动灯具、替换配光是空操作），
    等于把唯一可行的路堵死。现在改为路由到真实可行的动作。
    """
    ir = {
        "storeys": [{"spaces": [{
            "id": "R1", "name": "R1",
            "polygon": [[0, 0], [3, 0], [3, 4], [0, 4]],
            "luminaires": [{"kind": "point", "x": 1.0, "y": 1.0, "z": 2.8}],
        }]}],
    }
    ir_path = tmp_path / "given_ir.json"
    ir_path.write_text(json.dumps(ir), encoding="utf-8")
    picked = lamp_pick.pick(ir_path=str(ir_path), criteria={"E_avg": 300})
    pick_path = tmp_path / "pick.json"
    pick_path.write_text(json.dumps(picked, ensure_ascii=False), encoding="utf-8")

    calls = []

    def fake_call(action, params):
        calls.append((action, params))
        if action.endswith("import_luminaire"):
            return {"ok": True, "steps": 3, "prototype": "panel_36w", "verified": False}
        # 注册表 handler 返回平铺回执（不是 {data: ...} 包装）
        return {"ok": True, "steps": 6, "placed": 1, "requested": 1}

    monkeypatch.setattr(lamp_pick, "_call_real", fake_call)
    out = lamp_pick.send(str(pick_path))

    assert out["ok"] is True, out
    assert out["results"][0]["placed"] == 1, "落了几盏必须从平铺回执里读到"
    assert out["results"][0]["requested"] == 1
    actions = [a for a, _ in calls]
    assert lamp_pick.REAL_PLACE not in actions, "图纸灯位不能走自动排布"
    assert actions == [lamp_pick.REAL_IMPORT, lamp_pick.REAL_PLACE_AT]

    placed = [p for a, p in calls if a == lamp_pick.REAL_PLACE_AT][0]
    row = placed["placements"][0]
    assert row["x"] == 1.0 and row["y"] == 1.0 and row["z"] == 2.8
    assert row["prototype"] == "panel_36w"
    assert out["results"][0]["mode"] == "at_drawing_coords"


def test_send_external_without_z_is_refused(lamp_pick, env, monkeypatch, tmp_path):
    """缺安装高度就如实拒绝：猜一个层高会让整片灯位偏高度，而数量校验看不出来。"""
    ir = {
        "storeys": [{"spaces": [{
            "id": "R1", "name": "R1",
            "polygon": [[0, 0], [3, 0], [3, 4], [0, 4]],
            "luminaires": [{"kind": "point", "x": 1.0, "y": 1.0}],
        }]}],
    }
    ir_path = tmp_path / "noz_ir.json"
    ir_path.write_text(json.dumps(ir), encoding="utf-8")
    picked = lamp_pick.pick(ir_path=str(ir_path), criteria={"E_avg": 300})
    pick_path = tmp_path / "pick1.json"
    pick_path.write_text(json.dumps(picked, ensure_ascii=False), encoding="utf-8")

    called = []
    monkeypatch.setattr(lamp_pick, "_call_real",
                        lambda a, p: called.append(a) or {"ok": True})
    out = lamp_pick.send(str(pick_path))

    assert out["ok"] is False
    assert "缺 z" in out["error"]
    assert called == [], "数据不全时不该起任何真机动作"


def test_send_external_count_mismatch_is_refused(lamp_pick, env, monkeypatch, tmp_path):
    """确认数量与图纸灯位数不一致时不许送：那说明方案和图纸已经对不上。"""
    ir = {
        "storeys": [{"spaces": [{
            "id": "R1", "name": "R1",
            "polygon": [[0, 0], [3, 0], [3, 4], [0, 4]],
            "luminaires": [{"kind": "point", "x": 1.0, "y": 1.0, "z": 2.8}],
        }]}],
    }
    ir_path = tmp_path / "mm_ir.json"
    ir_path.write_text(json.dumps(ir), encoding="utf-8")
    picked = lamp_pick.pick(ir_path=str(ir_path), criteria={"E_avg": 300})
    picked["luminaires"][0]["count"] = 3       # 人为制造不一致
    pick_path = tmp_path / "pick2.json"
    pick_path.write_text(json.dumps(picked, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(lamp_pick, "_call_real", lambda a, p: {"ok": True})
    out = lamp_pick.send(str(pick_path))

    assert out["ok"] is False
    assert "不一致" in out["error"]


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
