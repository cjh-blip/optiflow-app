# -*- coding: utf-8 -*-
"""国标条文库：上传 PDF → 按「第 X.X.X 条」切条入库 → 关键词检索，返回条款号/原文/页码。

钉三件事：
① 条文切分按国标排版惯例（第 5.2.1 条 开头），每条带页码；
② 扫描件或非文本 PDF 抽不出条文时不报错，如实返回 clauses=0 加一句人话；
③ 检索按字符覆盖打分，命中返回 {clause_no, quote, page}，供报告「对标」引用。
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "standalone"))

import pytest  # noqa: E402

fitz = pytest.importorskip("fitz", reason="测试用 PyMuPDF 造样例 PDF")


def _make_std_pdf(tmp_path: Path) -> Path:
    doc = fitz.open()
    page = doc.new_page()
    text = (
        "建筑照明设计标准 GB 50034\n\n"
        "第5.2.1条 办公室、会议室等场所的照度标准值为300 lx，参考平面为0.75m水平面。\n\n"
        "第5.2.2条 照度均匀度不应低于0.6，显色指数不应低于80。\n\n"
        "第5.3.1条 灯具的功率密度限值应符合本标准附录A的规定。\n\n"
        "第6.1.1条 当工作场所照度低于标准值时，应补充局部照明。\n"
    )
    page.insert_text((72, 72), text, fontname="china-s", fontsize=11)
    p = tmp_path / "gb_sample.pdf"
    doc.save(p)
    doc.close()
    return p


def test_ingest_then_search_returns_clause_with_page(tmp_path):
    import criteria_lib  # noqa: PLC0415

    pdf = _make_std_pdf(tmp_path)
    r = criteria_lib.ingest_pdf(str(pdf), str(tmp_path / "lib"))
    assert r["ok"] is True
    assert r["clauses"] >= 4, r

    hits = criteria_lib.search("会议室 照度 标准值", str(tmp_path / "lib"), k=3)
    assert hits, "检索无命中"
    assert hits[0]["clause_no"].startswith("5.2"), hits
    assert {"clause_no", "quote", "page"} <= set(hits[0])


def test_search_returns_page_number(tmp_path):
    import criteria_lib  # noqa: PLC0415

    pdf = _make_std_pdf(tmp_path)
    criteria_lib.ingest_pdf(str(pdf), str(tmp_path / "lib"))
    hits = criteria_lib.search("功率密度", str(tmp_path / "lib"), k=1)
    assert hits and hits[0]["page"] >= 1


def test_scanned_pdf_reports_zero_clauses_not_error(tmp_path):
    import criteria_lib  # noqa: PLC0415

    doc = fitz.open()
    doc.new_page()  # 无文本层，模拟扫描件
    p = tmp_path / "scan.pdf"
    doc.save(p)
    doc.close()
    r = criteria_lib.ingest_pdf(str(p), str(tmp_path / "lib2"))
    assert r["ok"] is True
    assert r["clauses"] == 0
    assert "未抽取" in r.get("note", "")


def test_ingest_is_idempotent(tmp_path):
    import criteria_lib  # noqa: PLC0415

    pdf = _make_std_pdf(tmp_path)
    first = criteria_lib.ingest_pdf(str(pdf), str(tmp_path / "lib"))
    second = criteria_lib.ingest_pdf(str(pdf), str(tmp_path / "lib"))
    assert first["clauses"] == second["clauses"]
