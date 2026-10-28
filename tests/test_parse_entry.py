# -*- coding: utf-8 -*-
"""解析入口的坏输入：给人话，不甩带本机路径的 traceback。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"


@pytest.fixture(scope="module")
def core():
    if str(STANDALONE) not in sys.path:
        sys.path.insert(0, str(STANDALONE))
    import core as core_mod
    return core_mod


def test_missing_dxf_gives_human_error(core, tmp_path):
    out = core.run_parser(str(tmp_path / "没有这张图.dxf"), None, tmp_path / "ir.json")
    assert out["ok"] is False
    assert "不存在" in out["error"]
    assert "Traceback" not in out["error"]


def test_directory_as_dxf_gives_human_error(core, tmp_path):
    folder = tmp_path / "一个目录.dxf"
    folder.mkdir()
    out = core.run_parser(str(folder), None, tmp_path / "ir.json")
    assert out["ok"] is False
    assert "不存在" in out["error"] or "不是文件" in out["error"]
    assert "Traceback" not in out["error"]
