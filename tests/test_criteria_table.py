# -*- coding: utf-8 -*-
"""判据表溯源字段：每条规则必须带条款号与校对后的条文正文。

为什么单开一个文件：判据表是人工复核的真相源，它的结构约束与 criteria_lib
（PDF 摄入与检索）是两件事；挂进 test_criteria_lib.py 会被那边的
`fitz = pytest.importorskip(...)` 连带跳过，保护就落空了。

两条硬约束（2026-10-28 立，依据 GB/T 50034-2024 原文核对）：
① `clause` 是条款号（5.3.2 / 6.3.5），不是表号；`table` 单独记表号且带「表」字；
② `quote` 是校对后的干净原文——知识库是 OCR 索引，`≤` 被识别成「主二/王三」、
   `W/m²` 被识别成 `CW/m2`，这些乱码一律不许进字段。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

CRITERIA = Path(__file__).resolve().parent.parent / "standalone" / "criteria"
FILES = ("criteria_meeting_room.json", "criteria_project_208.json")

# 知识库 OCR 里的典型错字（见知识库 MD 表内文本）
OCR_JUNK = ("主二", "王三", "CW/m2", "R, ", "O. 60", "。 .60")


def _rules(name: str) -> list[dict]:
    data = json.loads((CRITERIA / name).read_text(encoding="utf-8"))
    scenes = data.get("scenes") or {}
    return [r for scene in scenes.values() for r in (scene.get("criteria") or [])]


@pytest.mark.parametrize("name", FILES)
def test_every_rule_has_clause_and_clean_quote(name: str) -> None:
    rules = _rules(name)
    assert len(rules) == 5, f"{name} 规则数变了：{len(rules)}"
    for rule in rules:
        metric = rule.get("metric")
        clause = rule.get("clause")
        assert clause, f"{name} · {metric} 缺条款号"
        assert re.fullmatch(r"\d+(\.\d+)+", clause), f"{name} · {metric} 条款号格式不对：{clause}"
        table = rule.get("table") or ""
        assert table.startswith("表"), f"{name} · {metric} 表号该带「表」字：{table}"
        quote = rule.get("quote") or ""
        assert len(quote) >= 10, f"{name} · {metric} 条文正文太短：{quote!r}"
        for junk in OCR_JUNK:
            assert junk not in quote, f"{name} · {metric} 的 quote 含 OCR 乱码：{junk!r}"


@pytest.mark.parametrize("name", FILES)
def test_lpd_quote_keeps_the_target_value_clause(name: str) -> None:
    """6.3.5 的前半句指向 GB 55015（现行值，本库未收录全文），只有目标值落本表。

    quote 里必须带「目标值应符合表 6.3.5 的规定」，否则等于把现行值当成本表依据。
    """
    lpd = next(r for r in _rules(name) if r["metric"] == "lpd_target")
    assert lpd["clause"] == "6.3.5"
    assert lpd["table"].replace(" ", "") == "表6.3.5"
    assert "目标值应符合表 6.3.5 的规定" in lpd["quote"]


@pytest.mark.parametrize("name", FILES)
def test_project_overrides_carry_clause_too(name: str) -> None:
    """项目加严行也要能追到依据（它改的是国标值，依据仍是同一条）。"""
    data = json.loads((CRITERIA / name).read_text(encoding="utf-8"))
    for row in data.get("project_overrides") or []:
        assert row.get("clause"), f"{name} · overrides.{row.get('metric')} 缺条款号"
