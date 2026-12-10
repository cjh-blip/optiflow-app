# -*- coding: utf-8 -*-
"""灯库清单契约：能列出、能筛、缺件如实标。

为什么值得单独一套
------------------
2026-12-10 之前的真实状态是「底层已有 26 件带 IES 灯库」——但随包那份灯库的字段叫
``ies_file``，而加载器只认 ``ies``/``ies_path``，于是**一件都读不出来**；
``samples/lamp_lib.json`` 又从来没随包发出去。用户在界面上看到的就是「灯库不可读」。

这套测试钉住三件事，防止再退回那个状态：

1. 随包 26 件必须真能列出来，且每件 ``ies_ok=true``；
2. ``flux_lm`` 为空时用 ``flux_lm_photometric`` 补，并带 ``flux_source``（不凭空造数）；
3. IES 缺件的条目**照样列**，只标 ``ies_ok=false``——列表里消失比标红更难查。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

STANDALONE = Path(__file__).resolve().parent.parent / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

LIB = STANDALONE / "optiflow_repo" / "assets" / "ies" / "lamp_library.json"


@pytest.fixture()
def app_module():
    import app  # noqa: PLC0415

    return app


def test_vendored_library_really_lists_all_26(app_module) -> None:
    """随包灯库必须真读出 26 件，且 IES 全部可用（不是「文件在但字段对不上」）。"""
    got = app_module._lamp_catalog({})
    assert got["ok"] is True, got
    assert got["total"] == 26
    assert got["ies_ready"] == 26, "有条目 IES 不可用，随包灯库不完整"


def test_flux_falls_back_to_photometric_and_says_so(app_module) -> None:
    """flux_lm 为空时用 IES 积分值，并且 flux_source 要写清来源，不许编造额定值。"""
    items = app_module._lamp_catalog({"limit": 26})["items"]
    missing = [i for i in items if not i["flux_lm"]]
    assert not missing, f"这些条目没有可用光通量：{[i['sku'] for i in missing]}"
    integrated = [i for i in items if i["flux_source"] == "ies_integrated"]
    assert integrated, "26 件里应有来自配光积分的条目（flux_lm 原本为 null）"


def test_filters_narrow_but_never_invent(app_module) -> None:
    """筛选只做减法：结果必须是全集的子集，且每条都满足条件。"""
    everything = {i["sku"] for i in app_module._lamp_catalog({})["items"]}
    got = app_module._lamp_catalog({"max_power": 35, "cct_k": 4000})
    assert got["ok"] and got["count"] <= len(everything)
    assert {i["sku"] for i in got["items"]} <= everything
    for row in got["items"]:
        assert row["power_w"] is not None and row["power_w"] <= 35
        assert row["cct_k"] is None or abs(row["cct_k"] - 4000) <= 1


def test_missing_library_is_an_honest_failure(app_module) -> None:
    """灯库路径不存在就明说，不回落到别的库、也不返回空列表冒充成功。"""
    got = app_module._lamp_catalog({"lib_path": "D:/不存在/灯库.json"})
    assert got["ok"] is False
    assert got["code"] == "lamp_lib_missing"
    assert "不存在" in got["message"]


def test_entries_without_ies_are_listed_but_marked(app_module, tmp_path) -> None:
    """IES 缺件的条目要留在列表里并标 false——用户得看得见它缺什么。"""
    lib = tmp_path / "lib.json"
    lib.write_text(json.dumps({"items": [
        {"sku": "ok-lamp", "manufacturer": "T", "kind": "linear", "power_w": 30,
         "flux_lm": 3000, "cct_k": 4000, "ies_file": "real.ies"},
        {"sku": "broken-lamp", "manufacturer": "T", "kind": "point", "power_w": 10,
         "flux_lm": 800, "cct_k": 5000, "ies_file": "not-there.ies"},
    ]}, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "real.ies").write_text("IESNA:LM-63-2002\n", encoding="utf-8")

    got = app_module._lamp_catalog({"lib_path": str(lib)})
    assert got["ok"] is True
    by_sku = {r["sku"]: r for r in got["items"]}
    assert set(by_sku) == {"ok-lamp", "broken-lamp"}, "缺 IES 的条目被静默丢掉了"
    assert by_sku["ok-lamp"]["ies_ok"] is True
    assert by_sku["broken-lamp"]["ies_ok"] is False
    assert by_sku["broken-lamp"]["ies_path"].endswith("not-there.ies")

    only_ready = app_module._lamp_catalog({"lib_path": str(lib), "ies_only": True})
    assert [r["sku"] for r in only_ready["items"]] == ["ok-lamp"]
