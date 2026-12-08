# -*- coding: utf-8 -*-
"""国标判据可编辑：内置复核表 + 用户覆盖 + PDF 导入候选 + 达标判定。

钉四件事：
① 内置复核表只取 verified 行，用户覆盖只改数值、不改溯源；
② 恢复默认 = 覆盖表写空（不删文件）；
③ 条文数值候选从 clauses.json 抽，噪声靠人审（候选不自动生效）；
④ report.judge 用判据判定，不再写死 500 lx。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import criteria as criteria_mod  # noqa: E402


# ── ① 内置表 ────────────────────────────────────────────────
def test_builtin_rules_are_five_verified_rows():
    rules, source = criteria_mod.effective(Path(".") / "no-such-dir")
    assert len(rules) == 5, rules
    assert all(r.get("status") == "verified" for r in rules.values())
    assert "内置 GB/T 50034-2024 复核表" in source
    assert rules["illuminance_avg"]["value"] == 300
    assert rules["illuminance_avg"]["standard"] == "GB/T 50034-2024"
    assert rules["illuminance_avg"]["clause"] == "5.3.2"


# ── ② 覆盖与恢复 ────────────────────────────────────────────
def test_override_changes_value_keeps_provenance(tmp_path):
    criteria_mod.save_overrides({"uniformity_u0": 0.7}, tmp_path)
    rules, source = criteria_mod.effective(tmp_path)
    assert rules["uniformity_u0"]["value"] == 0.7
    assert rules["uniformity_u0"]["overridden"] is True
    # 溯源不许被覆盖冲掉
    assert rules["uniformity_u0"]["standard"] == "GB/T 50034-2024"
    assert rules["uniformity_u0"]["clause"] == "5.3.2"
    assert "本机覆盖 1 项" in source


def test_reset_writes_empty_overrides_file_keeps_it(tmp_path):
    criteria_mod.save_overrides({"ra": 90}, tmp_path)
    criteria_mod.reset_overrides(tmp_path)
    assert criteria_mod.overrides_path(tmp_path).is_file()      # 不删文件
    rules, source = criteria_mod.effective(tmp_path)
    assert rules["ra"]["value"] == 80
    assert not rules["ra"].get("overridden")
    assert "本机覆盖" not in source


def test_save_ignores_unknown_metrics_and_junk(tmp_path):
    out = criteria_mod.save_overrides(
        {"ra": "85", "not_a_metric": 1, "illuminance_avg": None}, tmp_path)
    assert set(out) == {"ra", "illuminance_avg"}
    assert out["ra"] == 85.0
    assert out["illuminance_avg"] is None                        # None = 撤销覆盖


# ── ③ 判定与判据串 ──────────────────────────────────────────
def test_judge_ops_and_missing_value(tmp_path):
    rules, _ = criteria_mod.effective(tmp_path)
    ok, clause = criteria_mod.judge("illuminance_avg", 310, rules)
    assert ok is True and "300" in clause and "lx" in clause
    ok, _ = criteria_mod.judge("illuminance_avg", 290, rules)
    assert ok is False
    ok, clause = criteria_mod.judge("ugr", 22, rules)
    assert ok is False and "19" in clause
    ok, _ = criteria_mod.judge("ugr", None, rules)
    assert ok is None
    ok, clause = criteria_mod.judge("no_such_metric", 1, rules)
    assert ok is None and clause == "无判据"


# ── ④ 导入候选（人审，不自动生效） ───────────────────────────
def test_extract_values_returns_candidates_only_after_ingest(tmp_path):
    import criteria_lib

    assert criteria_lib.extract_values(str(tmp_path)) == []      # 没入库 → 空
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "clauses.json").write_text(json.dumps({"clauses": [
        {"clause_no": "5.2.1", "page": 12,
         "quote": "第5.2.1条 办公室、会议室等场所的照度标准值为300 lx，参考平面为0.75m水平面。"},
        {"clause_no": "5.2.2", "page": 12,
         "quote": "第5.2.2条 照度均匀度不应低于0.6，一般显色指数Ra不应低于80。"},
        {"clause_no": "6.3.5", "page": 45,
         "quote": "第6.3.5条 办公室照明功率密度现行值应符合GB 55015的规定，目标值为6.5 W/m²。"},
        {"clause_no": "9.9.9", "page": 99,
         "quote": "第9.9.9条 本条没有数值，纯文字描述。"},
    ]}, ensure_ascii=False), encoding="utf-8")

    cands = criteria_lib.extract_values(str(lib))
    assert len(cands) == 3, cands                              # 纯文字那条不进候选
    by_no = {c["clause_no"]: c["values"] for c in cands}
    assert by_no["5.2.1"]["illuminance_avg"] == 300.0
    assert by_no["5.2.2"]["uniformity_u0"] == 0.6
    assert by_no["5.2.2"]["ra"] == 80.0
    assert by_no["6.3.5"]["lpd_target"] == 6.5
    # 候选不落盘、不覆盖：这只是给人看的
    rules, _ = criteria_mod.effective(tmp_path)
    assert rules["illuminance_avg"]["value"] == 300            # 内置值没被候选动过


# ── ⑤ report.judge 不再写死 ─────────────────────────────────
def test_report_judge_uses_criteria(tmp_path):
    sys.path.insert(0, str(STANDALONE / "tools"))
    import report  # noqa: PLC0415

    rules, _ = criteria_mod.effective(tmp_path)
    d = {"avg_lx": 250, "min_lx": 200, "max_lx": 300, "u0": 0.55,
         "ugr": None, "cri": 85, "lpd_w_m2": 7.2, "cct_k": 4000}
    rows = report.judge(d, rules)
    by_name = {r[0]: r for r in rows}
    assert by_name["维持平均照度 Ē"][3] is False               # 250 < 300
    assert by_name["照度均匀度 U₀"][3] is False                # 0.55 < 0.6
    assert by_name["显色指数 Ra"][3] is True
    assert by_name["相关色温 CCT"][3] is True
    assert by_name["统一眩光值 UGR"][3] is None                # 未取到 → 无法判

    # 用户把目标照度改低（覆盖）后，判定跟着走
    rules["illuminance_avg"] = {**rules["illuminance_avg"], "value": 250}
    rows2 = report.judge(d, rules)
    assert {r[0]: r for r in rows2}["维持平均照度 Ē"][3] is True
