# -*- coding: utf-8 -*-
"""Task 5.3 离线部分：交付包 manifest_sha256.json、revision 台账与轻量自包含方案报告.html 测试。"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402

_REAL_EVO = STANDALONE / "runs" / "run-cd64e714ee" / "artifacts" / "room.evo"
_SAMPLE_PDF = HERE / "tests" / "fixtures" / "sample_report.pdf"


def _make_evo(path: Path) -> Path:
    lines = [
        "ISO-10303-21;",
        "HEADER;",
        "ENDSEC;",
        "DATA;",
        "#1 = LuminairePrototype (1, 'g1', (#2, #4), #99, #98);",
        "#2 = AdministrationDataPropertySet (1, 'a1', #1, #3);",
        "#3 = AdministrationData ('00-01', -1, .StandardFile., .RealProduct.);",
        "#4 = ProductDataPropertySet (1, 'p1', #1, #5);",
        "#5 = ProductData ('OPPLE', '', #6, $);",
        "#6 = LanguageDependentTextContainer (((0, ((.ArticleNo., '140043972'), (.ArticleName., 'LEDPanelRc-33W'), (.FileName., 'opple_ledpanelrc-g-re298-33w-4000-wh-ct%2Eies')))));",
    ]
    for i in range(1, 29):
        lines.append(f"#{10 + i} = LuminaireElement ({i}, 'e-{i}', (0,0,0), #1, #2, #3);")
    pairs = ", ".join(f"(#{10 + i}, #99)" for i in range(1, 29))
    lines.append(f"#100 = RelDefinesByPrototype (1, 'rel-1', ({pairs}), #1);")
    lines.extend(["#200 = Space (1, '208', (#1));", "ENDSEC;", "END-ISO-10303-21;"])
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Project/ProjectData/ProjectData.dat", "\n".join(lines).encode("utf-8"))
        zf.writestr("Project/STF/room.tmp", b"STF")
    return path


def test_delivery_manifest_sha256_standalone_html_and_revision_v1_v2(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)
    monkeypatch.setattr(app, "TOKEN", "")

    run_id = app._ensure_run({}, kind="delivery_v53")
    art_dir = app._run_artifact_dir(run_id)
    art_dir.mkdir(parents=True, exist_ok=True)

    evo = _make_evo(art_dir / "room.evo")
    pdf = art_dir / "report.pdf"
    if _SAMPLE_PDF.is_file():
        pdf.write_bytes(_SAMPLE_PDF.read_bytes())
    else:
        pdf.write_bytes(b"%PDF-1.4\nFAKE_PDF\n")

    # 先通过 handoff_ingest 登记 V1（real_results + dialux_report）
    st_ing, b_ing = app._handoff_ingest({"run_id": run_id, "evo": str(evo), "pdf": str(pdf)})
    assert st_ing == 200 and b_ing["revision"] == "V1"

    # 再补入多面/计算点抽取结果，验证打包交付生成 V2 + 自包含方案报告.html
    (art_dir / "overlay.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100"/></svg>',
        encoding="utf-8",
    )
    (art_dir / "lamp_candidates.json").write_text(
        json.dumps({
            "items": [{
                "model": "LEDPanelRc-33W",
                "sku": "ledpanelrc-33w",
                "manufacturer": "OPPLE",
                "power_w": 33.0,
                "flux_lm": 3500,
                "ies_sha256": "11951f3f66a2c68f12a559a447739e227b9b36e3e0630aea07c4a69af86f29a0",
                "cct_k": 4000,
                "cri": 90,
                "source_url": "内置库",
            }]
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    _real_sha = (
        "11951f3f66a2c68f12a559a447739e227b9b36e3e0630aea07c4a69af86f29a0"
    )
    (art_dir / "lamp_plan.json").write_text(
        json.dumps({
            "groups": [{
                "id": "g1",
                "model": "LEDPanelRc-33W",
                "sku": "ledpanelrc-33w",
                "count": 28,
                "ies_path": str(STANDALONE / "optiflow_repo" / "assets" / "ies"
                                / "opple_ledpanelrc-g-re298-33w-4000-wh-ct.ies"),
                "ies_sha256": _real_sha,
            }]
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (art_dir / "report.json").write_text(
        json.dumps({
            "avg_lx": 780.0,
            "u0": 0.78,
            "ugr": 18.2,
            "cri": 92,
            "cct_k": 4000,
            "lpd_w_m2": 8.4,
            "surfaces": [
                {"name": "办公桌 A", "height_m": 0.75, "avg_lx": 790.0, "min_lx": 620.0, "max_lx": 950.0, "u0": 0.78, "compliant": True},
            ],
            "points": [
                {"name": "十字桌点 1", "height_m": 0.75, "lx": 815.0, "judged": "point", "compliant": True},
            ],
            "room_workplane": {"name": "WP1", "avg_lx": 720.0, "u0": 0.31},
            "desktop_summary": {"count": 1, "all_compliant": True, "worst_name": "办公桌 A"},
            "luminaire_count": 28,
            "luminaire_types": [
                {"model": "LEDPanelRc-33W", "count": 28}
            ],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    # 再打包交付 → 递增为 V2，complete=True
    d1 = app._build_delivery(run_id, str(evo), str(pdf), "请核对桌面与指纹")
    assert d1["ok"] is True
    assert d1["complete"] is True
    assert d1["revision"] == "V2"

    zip_path = Path(d1["zip"])
    assert zip_path.is_file()
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        assert {"manifest_sha256.json", "方案报告.html", "方案说明.md", "证据/artifacts.json"}.issubset(names)

        msha = json.loads(zf.read("manifest_sha256.json").decode("utf-8"))
        assert msha["complete"] is True
        assert msha["revision"] == "V2"
        for item in msha["files"]:
            raw = zf.read(item["path"])
            assert len(raw) == item["bytes"]
            assert hashlib.sha256(raw).hexdigest() == item["sha256"]

        html_raw = zf.read("方案报告.html")
        assert len(html_raw) < 512 * 1024
        html_txt = html_raw.decode("utf-8")
        assert not re.search(r'https?://(?!www\.w3\.org/2000/svg)', html_txt)
        assert "<svg" in html_txt
        assert "办公桌 A" in html_txt
        assert "十字桌点 1" in html_txt
        assert "WP1" in html_txt
        assert "11951f3f" in html_txt
        # 计算点表段内不包含 U₀ 表头
        pt_sec = html_txt.split("计算点照度明细（无 U₀ 项）", 1)[1].split("</section>", 1)[0]
        assert "U₀" not in pt_sec

    snap = app._workflow().status(run_id)
    assert snap["details"]["revision"] == "V2"
    assert [r["revision"] for r in snap["details"]["revisions"]] == ["V1", "V2"]
    assert snap["stage"] == "delivered"

    # 故意缺 .evo 调用一次离线打包 → complete=False 且 manifest_sha256 如实记录 missing_count > 0
    d_inc = app._build_delivery("", None, str(pdf), "")
    assert d_inc["complete"] is False
    assert d_inc["manifest_sha256"]["complete"] is False
    assert d_inc["manifest_sha256"]["missing_count"] > 0
