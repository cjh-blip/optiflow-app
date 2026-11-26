# -*- coding: utf-8 -*-
"""样例元数据的契约：层高是"假设"还是"实测"，必须一眼可辨。

为什么值得单独一套
------------------
208 的层高在历史上有过 **2.8 / 3.8 / 3.98 / 4.0** 四个值，而且每一个都能在某个
文档里找到"出处"。2026-11-26 逐个核过：

* **2.8** —— 来自 2026-07-24 的旧周报，标注"现场实测"，但同一张表把房间写成
  `6m × 3m`、`~18m²`；真实房间是 `11.9 × 8.78 m`、`104.5 m²`。**整张表是错的**，
  2.8 不可采信。
* **3.8** —— 原 `208会议室.evo`（2026-06-22）里手输的值。
* **3.98** —— `数据分析摘要_20260630.md`「高安装高度（3.98 m）」与
  `_归档/scripts/ppt_info.json`「长11.9m×宽8.78m×高3.98m」。**与正确的房间尺寸
  同源**，出现在交付文档与汇报 PPT 源文件里，最可信。
* **4.0** —— 2026-08 建模说明把它四舍五入成 "4.000"（并误记原值为 3.900）。

这四条互相矛盾，只有 3.98 站得住。但更重要的是：**它们全都是工程记录值，
没有一条是现场实测。** 所以 `ceiling_height_verified` 必须保持 false，
任何把它当实测往下传的改动都要被这套测试挡住。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

SAMPLES = Path(__file__).resolve().parent.parent / "standalone" / "samples"
SAMPLE_208 = SAMPLES / "208_真实工程回归" / "sample.json"
SAMPLE_BASELINE = SAMPLES / "会议室_规则8x6_300lx" / "sample.json"


def _load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ 208 真实工程

def test_208_ceiling_is_398_not_400() -> None:
    """208 取 3.98：这是唯一与正确房间尺寸同源的记录值。"""
    d = _load(SAMPLE_208)
    assert d["ceiling_height"] == pytest.approx(3.98)


def test_208_ceiling_is_not_verified() -> None:
    """工程记录值 ≠ 实测。永远不能标 verified。"""
    d = _load(SAMPLE_208)
    assert d["ceiling_height_verified"] is False


def test_208_source_mentions_the_evidence() -> None:
    """出处必须能追到具体文档，否则下次又得重新考古。"""
    src = _load(SAMPLE_208)["ceiling_height_source"]
    for token in ("数据分析摘要", "3.98"):
        assert token in src, f"层高出处缺 {token}"


def test_208_source_warns_about_the_28_myth() -> None:
    """2.8 那条误记必须被显式否掉，否则以后还会被翻出来。

    它不是"另一个可能"，而是**错的**——那份周报把 104.5 m² 的房间记成 18 m²。
    """
    src = _load(SAMPLE_208)["ceiling_height_source"]
    assert "2.8" in src
    assert "不可采信" in src


def test_208_lists_the_other_candidate_values() -> None:
    """三个候选值都要留档，别再各自为政地重新发现一遍。"""
    alt = _load(SAMPLE_208)["ceiling_height_alternatives"]
    assert set(alt) == {"4.0", "3.8", "2.8"}
    assert "不可采信" in alt["2.8"]


# ------------------------------------------------------------------ 产品基线

def test_baseline_is_marked_synthetic() -> None:
    """规则 8×6 是合成样例，它的 4.0 不代表任何现场。"""
    d = _load(SAMPLE_BASELINE)
    assert d["ceiling_height_is_synthetic"] is True
    assert d["ceiling_height_verified"] is False


def test_baseline_source_says_it_is_not_a_real_room() -> None:
    src = _load(SAMPLE_BASELINE)["ceiling_height_source"]
    assert "不是真实房间" in src or "合成" in src


def test_baseline_does_not_borrow_208_value() -> None:
    """基线取整数 4.0，不跟 208 的 3.98 走——否则别的项目会带上 208 的特征。"""
    assert _load(SAMPLE_BASELINE)["ceiling_height"] == pytest.approx(4.0)


# ------------------------------------------------------------------ 全局兜底

def test_default_ceil_h_is_documented_as_assumption() -> None:
    """core.DEFAULT_CEIL_H 的注释必须说清"这是假设"，并解释为何不是 3.98。"""
    src = (Path(__file__).resolve().parent.parent
           / "standalone" / "core.py").read_text(encoding="utf-8")
    idx = src.find("DEFAULT_CEIL_H = 4.0")
    assert idx > 0
    head = src[max(0, idx - 1200):idx]
    assert "假设" in head
    assert "3.98" in head, "注释里要写明 208 的记录值是 3.98，避免被误改"


# ------------------------------------------------------------------ 一致性

def test_both_samples_declare_the_field() -> None:
    """两个样例都必须显式声明层高与来源，不许留空让代码去猜。"""
    for p in (SAMPLE_208, SAMPLE_BASELINE):
        d = _load(p)
        assert "ceiling_height" in d, p
        assert isinstance(d.get("ceiling_height_source"), str) and d["ceiling_height_source"]
        assert d["ceiling_height_verified"] is False, p
