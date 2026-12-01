# -*- coding: utf-8 -*-
"""抽数不许拿旧产物冒充这次的结果。

2026-12-01 走查实测：把 .dxf 填进「报告 PDF」再点抽数，界面报「抽数完成」，
端出上一轮的 Ē 899 lx。根因是判据写成「out_json 存在」——而它上一轮就在那儿。
本文件钉住：旧产物必须先清，失败必须报真原因。
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
sys.path.insert(0, str(STANDALONE))

import core  # noqa: E402


def _write_stale(path: Path) -> None:
    path.write_text('{"avg_lx": 899.0, "u0": 0.37}', encoding="utf-8")


def _broken_pdf(tmp_path: Path) -> Path:
    """后缀是 .pdf、内容不是 PDF：让它过掉话术前置，真的去跑一次抽数。"""
    p = tmp_path / "坏报告.pdf"
    p.write_bytes(b"not a real pdf at all")
    return p


def test_stale_output_does_not_count_as_success(tmp_path) -> None:
    out_json = tmp_path / "report.json"
    out_html = tmp_path / "report.html"
    _write_stale(out_json)

    r = core.extract_report(str(_broken_pdf(tmp_path)), out_html, out_json)

    assert r["ok"] is False
    assert not out_json.exists(), "旧 report.json 没被清掉：它会让下次再判成成功"
    assert "899" not in str(r.get("error", "")), "错误里不该出现上一轮的数"


def test_stale_html_is_cleared_too(tmp_path) -> None:
    """html 也是产物，同样会让人误以为这一轮跑过。"""
    out_json = tmp_path / "report.json"
    out_html = tmp_path / "report.html"
    out_html.write_text("<html>上一轮</html>", encoding="utf-8")

    core.extract_report(str(_broken_pdf(tmp_path)), out_html, out_json)

    assert not out_html.exists()


def test_guard_path_does_not_destroy_previous_artifacts(tmp_path) -> None:
    """后缀就不对时这一轮根本没跑——不该顺手把上一轮的产物删掉。"""
    out_json = tmp_path / "report.json"
    _write_stale(out_json)
    src = tmp_path / "布局图.dxf"
    src.write_text("0\nSECTION\n", encoding="utf-8")

    r = core.extract_report(str(src), tmp_path / "r.html", out_json)

    assert r["ok"] is False
    assert "不是 PDF" in r["error"]
    assert out_json.exists(), "没跑就把旧产物删了：这不是清理，是破坏"



def test_error_is_reported_as_last_line_not_traceback(tmp_path) -> None:
    """错误只要最后一行：完整 traceback 会淹没真正的原因。"""
    r = core.extract_report(str(tmp_path / "图纸.dxf"),
                            tmp_path / "report.html", tmp_path / "report.json")
    err = str(r.get("error", ""))
    assert "\n" not in err
    assert "Traceback" not in err


def test_non_pdf_says_so_in_plain_words(tmp_path) -> None:
    """填错类型时先按后缀挡：不该让 pymupdf 的异常名跑到界面上。"""
    src = tmp_path / "布局图.dxf"
    src.write_text("0\nSECTION\n", encoding="utf-8")
    r = core.extract_report(str(src), tmp_path / "r.html", tmp_path / "r.json")
    assert r["ok"] is False
    assert "不是 PDF" in r["error"]
    assert "pymupdf" not in r["error"]


def test_missing_file_says_so_in_plain_words(tmp_path) -> None:
    r = core.extract_report(str(tmp_path / "没有.pdf"), tmp_path / "r.html", tmp_path / "r.json")
    assert r["ok"] is False
    assert "文件不存在" in r["error"]

