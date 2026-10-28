# -*- coding: utf-8 -*-
"""国标条文库：PDF 入库、切条、检索（评审判词里的「上传国标 PDF 入库，按场所检索条文」）。

钉四件事：① 入库后条款数够用；② 每条命中带 clause_no / quote / page；③ 页码是真页码，
不是恒等于 1；④ 扫描件抽不出文本时给人话，不抛裸栈。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"
SAMPLE_STD_PDF = Path(__file__).resolve().parent / "fixtures" / "sample_std.pdf"


@pytest.fixture(scope="module")
def lib():
    if str(STANDALONE) not in sys.path:
        sys.path.insert(0, str(STANDALONE))
    import criteria_lib
    return criteria_lib


def test_sample_pdf_exists():
    assert SAMPLE_STD_PDF.exists(), (
        f"缺样例 {SAMPLE_STD_PDF}；先跑 python tests/fixtures/make_sample_std_pdf.py")


def test_ingest_then_search_returns_clause_with_page(lib, tmp_path):
    r = lib.ingest_pdf(str(SAMPLE_STD_PDF), str(tmp_path))
    assert r["ok"] is True
    assert r["clauses"] >= 3
    hits = lib.search("会议室 照度 标准值", str(tmp_path), k=3)
    assert hits
    assert all({"clause_no", "quote", "page"} <= set(h) for h in hits)
    assert any(h["clause_no"] == "3.1.1" for h in hits)


def test_page_number_is_real_page(lib, tmp_path):
    lib.ingest_pdf(str(SAMPLE_STD_PDF), str(tmp_path))
    hits = lib.search("眩光 UGR", str(tmp_path), k=3)
    top = next(h for h in hits if h["clause_no"] == "3.2.1")
    assert top["page"] == 2


def test_no_hit_returns_empty_list(lib, tmp_path):
    lib.ingest_pdf(str(SAMPLE_STD_PDF), str(tmp_path))
    assert lib.search("地下车库 充电桩", str(tmp_path), k=3) == []


def test_scanned_pdf_gives_human_error(lib, tmp_path):
    from reportlab.pdfgen import canvas

    blank = tmp_path / "blank.pdf"
    c = canvas.Canvas(str(blank))
    c.showPage()
    c.save()
    r = lib.ingest_pdf(str(blank), str(tmp_path / "lib"))
    assert r["ok"] is False
    assert "条文" in r["error"]
