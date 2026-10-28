# -*- coding: utf-8 -*-
"""一句话入口：三句话映射到三个命令名，无命中给清单不猜。

计划里写的是 `parse`，注册表真实 id 是 `dialux.parse`（壳要能直接派发），
这里按真实 id 断言；其余两句与计划一致。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"


@pytest.fixture(scope="module")
def router():
    if str(STANDALONE) not in sys.path:
        sys.path.insert(0, str(STANDALONE))
    import command_router
    return command_router


@pytest.mark.parametrize("text,command", [
    ("帮我给这间办公室布灯", "lamp.pick"),
    ("把这个方案的报告导出来", "report.assemble"),
    ("先解析一下这张图", "dialux.parse"),
])
def test_route_maps_sentence_to_command(router, text, command):
    assert router.route(text)["command"] == command


def test_unknown_sentence_returns_zero_and_list(router):
    out = router.route("今天天气怎么样")
    assert out["command"] is None
    assert out["confidence"] == 0.0
    assert "dialux.parse" in out["available"]
