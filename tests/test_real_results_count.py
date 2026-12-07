# -*- coding: utf-8 -*-
"""读数数量校验：有选灯快照就必须对上，没有就明写「未核对」。

背景（2026-12-03 展示层核出来的）：`run-7cc4c7f161` 拿到 `delivered`，但

- `selection = null`、`confirmations = {}`；
- 图纸 28 盏，DIALux 里 56 盏（落了第二遍）；
- 报告照样出了，因为壳的读数走 `record_action(stage="real_results")`，
  绕过了平台 `RunManifest.record_real_results()` 的「落灯数 == 选灯数」校验。

这里直接钉住那个判定函数：**有快照真比，没快照说不核对**，两种都不许沉默。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

STANDALONE = Path(__file__).resolve().parent.parent / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

app = pytest.importorskip("app", reason="import 需要 standalone 目录与依赖")


def test_no_selection_is_declared_not_faked() -> None:
    ok, note = app._real_results_check({"selection": None}, 56)
    assert ok is True, "没有选灯快照不该直接判死（选灯入口还没接）"
    assert "未核对" in note, f"必须明写未核对：{note}"


def test_selection_counts_must_match() -> None:
    manifest = {"selection": {"items": [{"count": 16}, {"count": 12}]}}
    ok, note = app._real_results_check(manifest, 28)
    assert ok is True, note
    assert "28" in note

    ok, note = app._real_results_check(manifest, 56)
    assert ok is False, f"56 盏对 28 盏必须拦下：{note}"
    assert "数量不一致" in note


def test_total_count_field_also_accepted() -> None:
    ok, note = app._real_results_check({"selection": {"total_count": 7}}, 7)
    assert ok is True, note


def test_missing_actual_count_fails_when_selection_exists() -> None:
    ok, note = app._real_results_check({"selection": {"total_count": 7}}, None)
    assert ok is False, f"有快照却读不到数量，不能放过：{note}"
    assert "读不到" in note


# ---- 选灯快照：外部灯位由 IR 生成（界面选灯入口没接之前的唯一来源） ----


def _write_ir(tmp_path: Path, lums: list[dict]) -> Path:
    ir = {"storeys": [{"spaces": [{"id": "1", "name": "R", "luminaires": lums}]}]}
    p = tmp_path / "ir.json"
    p.write_text(__import__("json").dumps(ir, ensure_ascii=False), encoding="utf-8")
    return p


def test_selection_from_ir_groups_by_kind(tmp_path: Path) -> None:
    lums = ([{"x": 1.0, "y": 2.0, "z": 3.9, "kind": "point"}] * 16
            + [{"x": 4.0, "y": 5.0, "z": 3.9, "kind": "linear", "rot_z": 90}] * 12)
    sel = app._selection_from_ir(str(_write_ir(tmp_path, lums)),
                                 {"point": "NPTLED351", "linear": "LEDPanelRc"})
    assert sel["layout_source"] == "external"
    assert len(sel["placements"]) == 28, "灯位数必须与图纸一致"
    assert sum(i["count"] for i in sel["items"]) == 28
    skus = {i["sku"] for i in sel["items"]}
    assert skus == {"NPTLED351", "LEDPanelRc"}, skus
    assert sel["placements"][-1]["rotation"] == [0.0, 0.0, 90.0], "朝向不能丢"


def test_selection_without_luminaires_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        app._selection_from_ir(str(_write_ir(tmp_path, [])))


# ---- 落灯记账：回执说的 vs 工程里真有的 ----

def test_placement_evidence_flags_preexisting_lights(monkeypatch) -> None:
    """工程里本来就有 28 盏、又落 28 盏变 56：这是「又落了一遍」，要拦住。

    run-7cc4c7f161 的 56 盏就是 28 原有 + 28 又落一遍。落灯是加法、不清场，
    所以「落之前就有灯」本身就是问题，不能只看 期望=56、实际=56 自洽就放过。
    """
    monkeypatch.setattr(app, "_count_evo_luminaires", lambda evo: 56)
    receipt = {"data": {"requested": 28, "placed": 28, "failed": 0}}
    ev, text = app._placement_evidence(receipt, before=28, evo="x.evo")
    assert ev["baseline"] == 28 and ev["after"] == 56
    assert ev["preexisting"] == 28
    assert ev["blocked"] is True
    assert "本来就有 28 盏" in text


def test_placement_evidence_catches_short_placement(monkeypatch) -> None:
    """只落成 22 盏：工程里 28+22=50 ≠ 期望 56 → 不一致。"""
    monkeypatch.setattr(app, "_count_evo_luminaires", lambda evo: 50)
    receipt = {"data": {"requested": 28, "placed": 22, "failed": 6}}
    ev, text = app._placement_evidence(receipt, before=28, evo="x.evo")
    assert ev["expected"] == 56 and ev["after"] == 50
    assert ev.get("mismatch") is True
    assert "22/28" in text and "50" in text


def test_placement_evidence_without_evo_is_not_a_lie(monkeypatch) -> None:
    """读不到工程就留空，不拿回执的数字冒充「工程里有几盏」。"""
    monkeypatch.setattr(app, "_count_evo_luminaires", lambda evo: None)
    receipt = {"data": {"requested": 4, "placed": 4, "failed": 0}}
    ev, text = app._placement_evidence(receipt, before=None, evo=None)
    assert ev["after"] is None and ev["baseline"] is None
    assert ev["expected"] is None
    assert "回执落 4/4 盏" in text


# ---- 幂等重跑：同一批灯再落一遍，灯数不变才是对的（2026-12-07） ----

def test_placement_evidence_accepts_idempotent_rerun(monkeypatch) -> None:
    """工程里已有 28 盏、与清单逐位重合：去重后落 0 盏，总数仍是 28 —— 不是失败。

    这一条是「落灯是加法」的正面解：以前只要 baseline>0 就拦，永远没法重跑；
    现在按坐标抵掉之后，灯数不变就是对的。
    """
    monkeypatch.setattr(app, "_count_evo_luminaires", lambda evo: 28)
    receipt = {"data": {"requested": 28, "placed": 0, "failed": 0,
                        "already": 28, "deduped": True}}
    ev, text = app._placement_evidence(receipt, before=28, evo="x.evo")
    assert ev["expected"] == 28 and ev["after"] == 28
    assert ev["already"] == 28
    assert ev["blocked"] is False, text
    assert "幂等" in text


def test_placement_evidence_blocks_when_preexisting_but_none_matched(monkeypatch) -> None:
    """本来有 28 盏、一盏都没抵掉又落 28 盏：这才是 56 盏那种重复，必须拦。"""
    monkeypatch.setattr(app, "_count_evo_luminaires", lambda evo: 56)
    receipt = {"data": {"requested": 28, "placed": 28, "failed": 0,
                        "already": 0, "deduped": True}}
    ev, text = app._placement_evidence(receipt, before=28, evo="x.evo")
    assert ev["blocked"] is True
    assert "不重合" in text


def test_placement_evidence_partial_skip_still_reconciles(monkeypatch) -> None:
    """补落 6 盏、跳过 22 盏：期望 = 22 + 6 = 28，自洽即可。"""
    monkeypatch.setattr(app, "_count_evo_luminaires", lambda evo: 28)
    receipt = {"data": {"requested": 28, "placed": 6, "failed": 0,
                        "already": 22, "deduped": True}}
    ev, text = app._placement_evidence(receipt, before=22, evo="x.evo")
    assert ev["expected"] == 28 and ev["after"] == 28
    assert ev["blocked"] is False, text


def test_placement_evidence_reads_flat_receipt_too(monkeypatch) -> None:
    """壳侧 handler 的回执是平铺的（没有 data 层）；already 绝不能因层级读丢。"""
    monkeypatch.setattr(app, "_count_evo_luminaires", lambda evo: 28)
    # 壳侧真实形态：_cmd_place_luminaire_at 直接返回平铺字段
    receipt = {"steps": 4, "requested": 28, "placed": 0, "failed": 0,
               "already": 28, "deduped": True}
    ev, text = app._placement_evidence(receipt, before=28, evo="x.evo")
    assert ev["already"] == 28 and ev["placed"] == 0
    assert ev["blocked"] is False, text
