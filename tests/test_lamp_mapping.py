# -*- coding: utf-8 -*-
"""落灯方案契约：图纸灯位 ↔ 型号，能定就给，有歧义就 ask。

为什么值得单独一套
------------------
「多选几个型号」本身不难，难的是**哪一组灯位用哪个型号**。这个映射只能来自图纸：
图纸画了 16 个圆灯位 + 12 个条形灯位，用户选了 2 个型号——如果界面自己挑一个配上去，
就会造出「流程全绿、灯是错的」。所以这里的判据是：

* 一组只对一个型号 → 出方案；
* 一组对上多个 / 一个都对不上 → **ask**，并把候选列出来；
* 类型不兼容（线性配点式）→ ask，不静默改类型。

符号里的 ``-3``/``-12`` 是「第几盏」，不是型号；不归并就会得到「28 组各 1 盏」。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

STANDALONE = Path(__file__).resolve().parent.parent / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))


@pytest.fixture()
def app_module(tmp_path, monkeypatch):
    import app  # noqa: PLC0415

    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    return app


def _ir(tmp_path: Path, groups: list[tuple[str, str, int]]) -> Path:
    """造一份最小 IR：groups = [(symbol_base, kind, count)]。"""
    lum = []
    for sym, kind, n in groups:
        for i in range(n):
            lum.append({"symbol": f"{sym}-{i}", "x": 1.0 + i, "y": 2.0, "z": 3.0,
                        "kind": kind, "dims": {}})
    doc = {"storeys": [{"spaces": [{"id": "R1", "name": "测试房间",
                                    "polygon": [[0, 0], [8, 0], [8, 6], [0, 6]],
                                    "luminaires": lum}]}]}
    p = tmp_path / "ir.json"
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return p


def _skus(app_module, kinds: dict[str, int]) -> list[str]:
    """按类型取若干 real sku（用真实灯库，不造假数据）。"""
    items = app_module._lamp_catalog({})["items"]
    picked: list[str] = []
    for kind, n in kinds.items():
        got = [i["sku"] for i in items if i["kind"] == kind][:n]
        assert len(got) == n, f"灯库里 {kind} 型不够 {n} 个"
        picked.extend(got)
    return picked


def test_symbol_index_is_not_a_model(app_module, tmp_path) -> None:
    """28 盏同款灯必须归并成 1 组，而不是 28 组。"""
    ir = _ir(tmp_path, [("CIRCLE-r7.6", "point", 16), ("RECT-1555x300", "linear", 12)])
    groups = app_module._drawing_groups(json.loads(ir.read_text(encoding="utf-8")))
    assert sorted((g["symbol"], g["count"]) for g in groups) == [
        ("CIRCLE-r7.6", 16), ("RECT-1555x300", 12)]


def test_clean_mapping_writes_plan_with_fingerprints(app_module, tmp_path) -> None:
    """点式+线性各一个型号 → 出方案；每条都要带盏数与 IES 指纹。"""
    ir = _ir(tmp_path, [("CIRCLE-r7.6", "point", 16), ("RECT-1555x300", "linear", 12)])
    skus = _skus(app_module, {"panel": 1, "linear": 1})
    got = app_module._lamp_mapping({"skus": skus, "ir_path": str(ir)})
    assert got["status"] == "ok", got
    assert got["total_count"] == 28
    plan = json.loads(Path(got["plan_path"]).read_text(encoding="utf-8"))
    assert plan["kind"] == "lamp_plan"
    for g in plan["groups"]:
        assert g["count"] > 0 and g["sku"] and g["ies_sha256"]


def test_missing_kind_asks_instead_of_guessing(app_module, tmp_path) -> None:
    """只选了点式，图纸还有线性灯 → 必须 ask（不拿点式去凑）。"""
    ir = _ir(tmp_path, [("CIRCLE-r7.6", "point", 4), ("RECT-1555x300", "linear", 3)])
    got = app_module._lamp_mapping({"skus": _skus(app_module, {"panel": 1}),
                                    "ir_path": str(ir)})
    assert got["status"] == "ask"
    reasons = [q["reason"] for q in got["questions"]]
    assert "no_compatible_model" in reasons
    assert "plan_path" not in got, "ask 状态下不该产出方案文件"


def test_two_models_for_one_group_asks(app_module, tmp_path) -> None:
    """一组线性灯对上两个线性型号 → ask，并给出候选。"""
    ir = _ir(tmp_path, [("RECT-1555x300", "linear", 5)])
    got = app_module._lamp_mapping({"skus": _skus(app_module, {"linear": 2}),
                                    "ir_path": str(ir)})
    assert got["status"] == "ask"
    q = got["questions"][0]
    assert q["reason"] == "ambiguous" and len(q["options"]) == 2


def test_override_respects_kind_and_resolves(app_module, tmp_path) -> None:
    """用户在 ask 里点选后要能落地方案；点错类型仍要 ask。"""
    ir = _ir(tmp_path, [("RECT-1555x300", "linear", 5)])
    skus = _skus(app_module, {"linear": 2})
    ask = app_module._lamp_mapping({"skus": skus, "ir_path": str(ir)})
    gid = ask["questions"][0]["group"]

    ok = app_module._lamp_mapping({"skus": skus, "ir_path": str(ir),
                                   "assignments": {gid: skus[1]}})
    assert ok["status"] == "ok" and ok["total_count"] == 5

    panel = _skus(app_module, {"panel": 1})[0]
    bad = app_module._lamp_mapping({"skus": skus + [panel], "ir_path": str(ir),
                                    "assignments": {gid: panel}})
    assert bad["status"] == "ask"
    assert [q["reason"] for q in bad["questions"]] == ["override_incompatible"]


def test_no_drawing_luminaires_is_reported_not_guessed(app_module, tmp_path) -> None:
    """图里没有灯位就明说，不编一组出来。"""
    ir = _ir(tmp_path, [])
    got = app_module._lamp_mapping({"skus": _skus(app_module, {"panel": 1}),
                                    "ir_path": str(ir)})
    assert got["ok"] is False and got["code"] == "no_drawing_luminaires"
