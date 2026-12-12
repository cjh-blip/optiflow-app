# -*- coding: utf-8 -*-
"""Task 1.2：多工作面、计算点报告回读与 OLD_ACCOUNT 守卫回归测试。"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import fitz
import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"
PLAN_IMPORT_REPORT = HERE / "optiflow-plan-import" / "tools" / "report.py"
STANDALONE_REPORT = STANDALONE / "tools" / "report.py"

for _p in (str(STANDALONE), str(STANDALONE / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import core  # noqa: E402
import report as report_mod  # noqa: E402


def _make_pdf_from_text(path: Path, pages_text: list[str]) -> Path:
    """把多页纯文本写进临时 PDF 文本层（按字符集切换 china-s / helv）。"""
    doc = fitz.open()
    for page_text in pages_text:
        page = doc.new_page()
        y = 50
        for raw_ln in page_text.splitlines():
            ln = raw_ln.strip()
            if not ln:
                continue
            font = "china-s" if ("≥" in ln or "Ē" in ln or "₀" in ln or any("\u4e00" <= ch <= "\u9fff" for ch in ln)) else "helv"
            if y > 780:
                page = doc.new_page()
                y = 50
            page.insert_text((50, y), ln, fontname=font, fontsize=10)
            y += 14
    doc.save(str(path))
    doc.close()
    return path


def _build_12_desk_4_point_text(*, failing_desk_u0: float | None = None) -> str:
    """构造「整房 WP1 (U0=0.31) + 12 桌面 (U0=0.85~0.97) + 4 计算点」报告文本。"""
    lines = [
        "设计案",
        "摘要",
        "1",
        "地面",
        "97.66 m²",
        "照明功率密度",
        "9.71 W/m²",
        "工作面 (208 CAD Reconstruction)",
        "直角照度 (自适应)",
        "高度: 0.750 m, 边缘区: 0.000 m",
        "908 lx",
        "(≥ 500 lx)",
        "290 lx",
        "1240 lx",
        "0.31",
        "(≥ 0.60)",
        "0.23",
        "WP1",
    ]
    desk_specs = [
        ("LINEARC_022", 990, 812, 1050, 0.89, 0.85),
        ("LINEARC_024", 941, 800, 1010, 0.94, 0.88),
        ("LINEARC_025", 910, 780, 995, 0.91, 0.86),
        ("LINEARC_026", 850, 740, 960, 0.88, 0.84),
        ("LINEARC_027", 920, 790, 1005, 0.92, 0.87),
        ("LINEARC_028", 880, 745, 975, failing_desk_u0 if failing_desk_u0 is not None else 0.85, 0.81),
        ("LINEARC_030", 965, 820, 1040, 0.95, 0.90),
        ("LINEARC_032", 1010, 860, 1080, 0.97, 0.92),
        ("LINEARC_034", 930, 805, 1015, 0.90, 0.86),
        ("LINEARC_035", 895, 760, 980, 0.87, 0.83),
        ("LINEARC_036", 1020, 870, 1090, 0.96, 0.91),
        ("LINEARC_038", 905, 775, 990, 0.89, 0.85),
    ]
    for idx, (name, avg, mn, mx, u0, g2) in enumerate(desk_specs, start=2):
        lines.extend([
            name,
            "直角照度 (自适应)",
            "高度: 0.750 m, 边缘区: 0.000 m",
            f"{avg} lx",
            "(≥ 300 lx)",
            f"{mn} lx",
            f"{mx} lx",
            f"{u0:.2f}",
            "(≥ 0.60)",
            f"{g2:.2f}",
            f"WP{idx}",
        ])

    point_specs = [
        ("LINEARC_029_E15_3F18", 931, "CP1"),
        ("LINEARC_031_E15_3F18", 858, "CP2"),
        ("LINEARC_033_E15_3F17", 814, "CP3"),
        ("LINEARC_054_E15_3FF3", 747, "CP4"),
    ]
    for name, lx, cp in point_specs:
        lines.extend([
            name,
            "水平照度",
            "高度: 0.750 m",
            f"{lx} lx",
            cp,
        ])
    return "\n".join(lines)


def _assert_no_uniformity_key(obj) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = k.lower()
            assert "u0" not in kl and "uniform" not in kl, f"计算点不得出现均匀度键：{k}"
            _assert_no_uniformity_key(v)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_uniformity_key(item)


def test_wp1_plus_12_desks_and_4_points_parsed_and_judged_without_wp1_veto(tmp_path: Path) -> None:
    """核心验收：WP1(U0=0.31) + 12 桌面(0.85~0.97) + 4 计算点(931/858/814/747) 互不污染。"""
    text = _build_12_desk_4_point_text()
    d = report_mod.parse_numbers(text)
    rows = report_mod.judge(d)

    assert len(d["surfaces"]) == 13
    assert d["room_workplane"] is not None
    assert d["room_workplane"]["u0"] == 0.31
    assert d["room_workplane"]["role"] == "room_workplane"

    desks = [s for s in d["surfaces"] if s["role"] == "desk"]
    assert len(desks) == 12
    assert d["avg_lx"] == 850.0
    assert d["u0"] == 0.85
    assert d["desktop_summary"]["count"] == 12
    assert d["desktop_summary"]["worst_avg_surface"] == "LINEARC_026"
    assert d["desktop_summary"]["worst_u0_surface"] == "LINEARC_028"
    assert d["desktop_summary"]["all_compliant"] is True
    assert d["desktop_summary"]["passed_count"] == 12
    assert d["desktop_summary"]["failed_count"] == 0

    by_label = {label: (got, ok) for label, _clause, got, ok in rows}
    assert by_label["维持平均照度 Ē"][1] is True
    assert by_label["照度均匀度 U₀"][1] is True
    assert "LINEARC_028" in by_label["照度均匀度 U₀"][0]

    assert len(d["points"]) == 4
    assert [p["lx"] for p in d["points"]] == [931.0, 858.0, 814.0, 747.0]
    assert all(p["judged"] == "point" for p in d["points"])
    _assert_no_uniformity_key(d["points"])

    html_doc = report_mod.render_html(d, rows, tmp_path / "dummy.pdf")
    assert "逐工作面明细（每工作面独立一行，不合并）" in html_doc
    assert "计算点明细（只判照度 E，不判 U₀）" in html_doc
    points_section = html_doc.split("计算点明细（只判照度 E，不判 U₀）", 1)[1].split("</table>", 1)[0]
    assert "U₀" not in points_section
    assert "整房参考（不参与桌面否决）" in html_doc


def test_single_failing_desk_causes_desktop_fail_and_reports_worst(tmp_path: Path) -> None:
    """12 张桌中只要有 1 张 U0=0.52 不达标，desktop_summary 与判定必须失败并指认该桌。"""
    text = _build_12_desk_4_point_text(failing_desk_u0=0.52)
    d = report_mod.parse_numbers(text)
    rows = report_mod.judge(d)

    assert d["desktop_summary"]["all_compliant"] is False
    assert d["desktop_summary"]["failed_count"] == 1
    assert d["desktop_summary"]["passed_count"] == 11
    assert d["desktop_summary"]["worst_u0_surface"] == "LINEARC_028"
    by_label = {label: (got, ok) for label, _clause, got, ok in rows}
    assert by_label["照度均匀度 U₀"][1] is False
    assert "LINEARC_028" in by_label["照度均匀度 U₀"][0]


def test_points_ignore_dash_and_support_four_line_and_three_line_layouts() -> None:
    """计算点值为 '-' / '–' 不得转成 0，且同时支持真机 4 行与紧凑 3 行版式。"""
    text = "\n".join([
        "计算点 1",
        "水平照度",
        "高度: 0.750 m",
        "931 lx",
        "CP1",
        "计算点 2",
        "E",
        "-",
        "计算点 3",
        "水平照度",
        "高度: 0.750 m",
        "–",
        "计算点 4",
        "E",
        "747 lx",
    ])
    d = report_mod.parse_numbers(text)
    assert [p["name"] for p in d["points"]] == ["计算点 1", "计算点 4"]
    assert [p["lx"] for p in d["points"]] == [931.0, 747.0]
    assert d["points"][0]["height_m"] == 0.75
    assert d["points"][1]["height_m"] is None
    _assert_no_uniformity_key(d["points"])


def test_multipage_duplicate_surfaces_are_deduped() -> None:
    """同一工作面在楼层页与房间页重复出现时去重，不出现重复行。"""
    page1 = "\n".join([
        "工作面 (208 CAD Reconstruction)",
        "直角照度 (自适应)",
        "高度: 0.750 m, 边缘区: 0.000 m",
        "908 lx", "(≥ 500 lx)", "290 lx", "1240 lx", "0.31", "(≥ 0.60)", "0.23", "WP1",
        "LINEARC_022",
        "直角照度 (自适应)",
        "高度: 0.750 m",
        "990 lx", "(≥ 300 lx)", "812 lx", "1050 lx", "0.89", "(≥ 0.60)", "0.85", "CS1",
    ])
    summary = "\n".join([
        "工作面", "Ē直角", "908 lx", "≥ 500 lx", "WP1", "Uo (g1)", "0.31", "≥ 0.60", "WP1",
    ])
    d = report_mod.parse_numbers(page1 + "\n" + summary + "\n" + page1)
    assert len(d["surfaces"]) == 2
    assert d["surfaces"][0]["index"] == "WP1"
    assert d["surfaces"][0]["name"] == "工作面 (208 CAD Reconstruction)"
    assert d["surfaces"][1]["index"] == "CS1"
    assert d["surfaces"][1]["name"] == "LINEARC_022"


def test_old_account_guard_four_branches(tmp_path: Path) -> None:
    """OLD_ACCOUNT 四分支：当日同值重算放行 / not_before 拦 / 09-10 旧时间拦 / 冻结指纹拦。"""
    same_val_text = "\n".join([
        "DIALux evo 14 照明计算报表",
        "856 lx",
        "(≥ 500 lx)",
        "329 lx",
        "1079 lx",
        "0.38",
        "(≥ 0.60)",
        "0.30",
        "高度工作面",
        "0.750 m",
    ])
    pdf = _make_pdf_from_text(tmp_path / "same_val.pdf", [same_val_text, "第二页\n照明功率密度\n13.53 W/m²"])
    out_html = tmp_path / "r.html"
    out_json = tmp_path / "r.json"

    # 1. 今日合法同值重算（无 not_before）：放行
    res_ok = core.extract_report(str(pdf), out_html, out_json)
    assert res_ok["ok"] is True
    assert res_ok["values"]["avg_lx"] == 856.0
    assert res_ok["values"]["u0"] == 0.38

    # 2. not_before 晚于 PDF mtime：拦截 report.old_account
    future_ts = time.time() + 120.0
    res_stale = core.extract_report(str(pdf), out_html, out_json, not_before=future_ts)
    assert res_stale["ok"] is False
    assert res_stale["code"] == "report.old_account"

    # 3. 历史 2026-09-10 文件 mtime（无 not_before）：拦截 report.old_account
    old_ts = 1788998400.0  # 2026-09-10T00:00:00Z
    os.utime(pdf, (old_ts, old_ts))
    res_legacy = core.extract_report(str(pdf), out_html, out_json)
    assert res_legacy["ok"] is False
    assert res_legacy["code"] == "report.old_account"

    # 4. 命中冻结 SHA-256 指纹：拦截 report.old_account
    now_ts = time.time()
    os.utime(pdf, (now_ts, now_ts))
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    d_parsed = report_mod.parse_numbers(same_val_text)
    blocked, msg = report_mod.check_old_account(pdf, d_parsed, frozen_sha256s={digest})
    assert blocked is True and "指纹" in (msg or "")


def test_single_surface_backward_compat_and_app_report_split() -> None:
    """单工作面旧格式保持向后兼容，且 app._report_split 透传 surfaces/points。"""
    sample_pdf = HERE / "tests" / "fixtures" / "sample_report.pdf"
    assert sample_pdf.exists()
    text = report_mod.extract_text(sample_pdf)
    d = report_mod.parse_numbers(text)
    assert d["avg_lx"] == 500.0
    assert d["u0"] == 0.60
    assert d["workplane_m"] == 0.85

    import app as app_mod
    multi_d = report_mod.parse_numbers(_build_12_desk_4_point_text())
    report_mod.judge(multi_d)
    _est, actual = app_mod._report_split(multi_d, None)
    assert len(actual["surfaces"]) == 13
    assert len(actual["points"]) == 4
    assert actual["room_workplane"]["u0"] == 0.31
    assert actual["desktop_summary"]["all_compliant"] is True


def test_dual_shell_report_py_byte_parity_and_standalone_run(tmp_path: Path) -> None:
    """standalone/tools/report.py 与 optiflow-plan-import/tools/report.py 必须逐字节一致且均可独立运行。"""
    assert STANDALONE_REPORT.read_bytes() == PLAN_IMPORT_REPORT.read_bytes()

    spec = importlib.util.spec_from_file_location("plan_import_report", PLAN_IMPORT_REPORT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    d = mod.parse_numbers(_build_12_desk_4_point_text())
    rows = mod.judge(d)
    assert d["desktop_summary"]["all_compliant"] is True
    assert len(rows) >= 5

    pdf = _make_pdf_from_text(tmp_path / "cli_multi.pdf", [_build_12_desk_4_point_text()])
    out_json = tmp_path / "cli.json"
    proc = subprocess.run(
        [sys.executable, str(PLAN_IMPORT_REPORT), "--pdf", str(pdf), "--out-json", str(out_json)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    loaded = json.loads(out_json.read_text(encoding="utf-8"))
    assert loaded["desktop_summary"]["all_compliant"] is True
    assert len(loaded["points"]) == 4
