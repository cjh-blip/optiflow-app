# -*- coding: utf-8 -*-
"""追加：壳侧交给平台的两种排除口径（默认用平台口径 / 调用方显式给）。"""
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


def _furniture():
    return [{"id": "LINEARC_022_E6_3CD9", "bbox": [3.9, 4.65, 9.2, 6.95],
             "height_m": 0.75, "rotation": 0.0}]


def test_defaults_to_platform_excludes_with_reasons(app_real, monkeypatch) -> None:
    """不传 exclude_ids 就用平台口径，并把「白板」这类理由带下去。

    漏掉白板会建出一块 7cm 宽的水平面、算出一个没意义的数——比多问一句贵得多。
    """
    seen: dict = {}

    def fake_run(action, params):
        seen["params"] = params
        return {"ok": True, "data": {"requested": 1, "created": 1, "failed": 0,
                                     "skipped": [], "save": True}}

    monkeypatch.setattr(app_real, "_run", fake_run)
    out = app_real._cmd_calc_surfaces(furniture=_furniture())

    excl = seen["params"]["exclude_ids"]
    assert isinstance(excl, dict)
    assert "039" in excl and "白板" in excl["039"]
    assert "001" in excl
    assert out["evidence"]["inputs"]["exclude_source"] == "platform"


def test_caller_excludes_win_and_are_labelled(app_real, monkeypatch) -> None:
    seen: dict = {}

    def fake_run(action, params):
        seen["params"] = params
        return {"ok": True, "data": {"created": 1, "requested": 1, "failed": 0,
                                     "skipped": [], "save": False}}

    monkeypatch.setattr(app_real, "_run", fake_run)
    out = app_real._cmd_calc_surfaces(furniture=_furniture(),
                                      exclude_ids={"022": "只要这一间"})
    assert seen["params"]["exclude_ids"] == {"022": "只要这一间"}
    assert out["evidence"]["inputs"]["exclude_source"] == "caller"


def test_list_form_is_still_accepted(app_real, monkeypatch) -> None:
    seen: dict = {}

    def fake_run(action, params):
        seen["params"] = params
        return {"ok": True, "data": {"created": 1, "requested": 1, "failed": 0,
                                     "skipped": [], "save": False}}

    monkeypatch.setattr(app_real, "_run", fake_run)
    out = app_real._cmd_calc_surfaces(furniture=_furniture(), exclude_ids=["039"])
    assert seen["params"]["exclude_ids"] == {"039": "调用方排除"}
    assert out["evidence"]["inputs"]["exclude_source"] == "caller"
