# -*- coding: utf-8 -*-
"""报告兜底：缺灯具布局图时也必须出六项指标（评审「报告生成」的底线）。

为什么单列一个测试文件：说明书承诺「灯具布置可以留空」，而报告原先依赖双输入。
这里钉三件事：① 单路（报表 PDF 文本层）抽数仍返回六项字典；② 缺的字段是 None 且
verdict 写「未取证」，不是静默消失；③ 顺带落一份 metrics.json 给交付打包用。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"
SAMPLE_PDF = Path(__file__).resolve().parent / "fixtures" / "sample_report.pdf"
PLATFORM = HERE.parent / "dialux-compiler-received" / "optiflow"

SIX = {"E_avg", "U0", "UGR", "Ra", "CCT", "LPD"}


@pytest.fixture(scope="module")
def core():
    if str(STANDALONE) not in sys.path:
        sys.path.insert(0, str(STANDALONE))
    if PLATFORM.is_dir():
        os.environ.setdefault("GUANGSHU_OPTIFLOW", str(PLATFORM))
    import core as core_mod
    return core_mod


def test_sample_pdf_exists():
    """样例缺失时明确报「先跑生成脚本」，不让抽数测试莫名其妙全红。"""
    assert SAMPLE_PDF.exists(), (
        f"缺样例 {SAMPLE_PDF}；先跑 python tests/fixtures/make_sample_report_pdf.py")


def test_report_without_luminaire_drawing_still_has_metrics(core, tmp_path):
    out = core.run_report(pdf=str(SAMPLE_PDF), lum_drawing=None, out_dir=str(tmp_path))
    assert out["ok"] is True
    assert SIX <= set(out["metrics"])
    assert out["metrics"]["E_avg"] == 500.0
    assert out["metrics"]["U0"] == 0.6
    assert out["metrics"]["LPD"] == 5.65
    assert out["metrics"]["Ra"] == 95.0
    assert out["metrics"]["CCT"] == 4000.0


def test_missing_metric_is_null_and_marked_untraced(core, tmp_path):
    out = core.run_report(pdf=str(SAMPLE_PDF), lum_drawing=None, out_dir=str(tmp_path))
    assert out["metrics"]["UGR"] is None
    assert out["verdict"]["UGR"] == "未取证"
    assert out["verdict"]["E_avg"] == "取证"


def test_report_writes_metrics_json_for_delivery(core, tmp_path):
    out = core.run_report(pdf=str(SAMPLE_PDF), lum_drawing=None, out_dir=str(tmp_path))
    metrics_json = Path(out["metrics_json"])
    assert metrics_json.name == "metrics.json" and metrics_json.exists()
    data = json.loads(metrics_json.read_text(encoding="utf-8"))
    assert SIX <= set(data)
    assert data["verdict"]["UGR"] == "未取证"


def test_missing_pdf_gives_human_error(core, tmp_path):
    out = core.run_report(pdf=str(tmp_path / "没有这份.pdf"), lum_drawing=None,
                          out_dir=str(tmp_path))
    assert out["ok"] is False
    assert "不存在" in out["error"] or "找不到" in out["error"]
