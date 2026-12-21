# -*- coding: utf-8 -*-
"""P0：同 run 灯具身份闭环回归（lamp_plan → .evo → report → HTML/JSON）。"""
from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402
import core_report  # noqa: E402

REAL_RUN = STANDALONE / "runs" / "run-b39216a60b" / "artifacts"
REAL_PDF = REAL_RUN / "report_pass2_fixed_092019.pdf"
REAL_PLAN = REAL_RUN / "lamp_plan.json"
REAL_EVO = REAL_RUN / "room.evo"
EXPECTED = [
    ("LEDPanelRc-G-Re298-33W-4000-WH-CT", 16, "11951f3f"),
    ("LEDTrunking-Module-L15-35W-4000-120-DALI", 12, "7aef02fe"),
]


def _plan_bytes() -> bytes:
    return b"IES_DATA_NOT_THE_CONTAINER"


def _write_plan(tmp_path: Path, *, sha_suffix: str = "0" * 64) -> Path:
    ies = tmp_path / "fixture.ies"
    ies.write_bytes(_plan_bytes())
    plan = {
        "groups": [{
            "id": "g1",
            "model": "MODEL-A",
            "sku": "sku-a",
            "count": 1,
            "ies_path": str(ies),
            "ies_sha256": sha_suffix,
        }],
    }
    path = tmp_path / "lamp_plan.json"
    path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    return path


def test_plan_is_authoritative_and_candidates_only_enrich_metadata(tmp_path: Path) -> None:
    plan_path = _write_plan(tmp_path, sha_suffix="abc123")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    candidates = {
        "items": [
            {
                "sku": "sku-a", "model": "MODEL-A", "ies_sha256": "abc123",
                "manufacturer": "ACME", "power_w": 35, "flux_lm": 5600,
                "cct_k": 4000, "cri": 90, "source_url": "catalog",
            },
            {
                "sku": "sku-a", "model": "MODEL-A", "ies_sha256": "other",
                "manufacturer": "WRONG",
            },
        ],
    }
    identity = core_report._lamp_identity_from_plan(plan, candidates, run_id="rid")
    assert identity["ok"] is True
    assert identity["totals"] == {"count": 1, "model_count": 1, "group_count": 1}
    item = identity["items"][0]
    assert item["model"] == "MODEL-A" and item["sku"] == "sku-a"
    assert item["manufacturer"] == "ACME" and item["cct_k"] == 4000
    assert item["metadata_status"] == "matched"

    missing_candidates = core_report._lamp_identity_from_plan(plan, None, run_id="rid")
    assert missing_candidates["ok"] is True
    assert missing_candidates["metadata_complete"] is False
    assert missing_candidates["items"][0]["manufacturer"] is None
    assert any("lamp_candidates.json" in w for w in missing_candidates["warnings"])


def test_report_and_ies_mismatch_fail_closed(tmp_path: Path) -> None:
    plan_path = _write_plan(tmp_path, sha_suffix="def456")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    report_ok = core_report._lamp_report_verify(
        plan, {"luminaire_types": [{"model": "MODEL-A", "count": 1}]}
    )
    assert report_ok["ok"] is True
    assert report_ok["evidence"]["ies_bytes_verified"] is False

    report_bad = core_report._lamp_report_verify(
        plan, {"luminaire_types": [{"model": "Opple", "count": 1}]}
    )
    assert report_bad["ok"] is False
    assert report_bad["code"] == "report_model_missing"

    ies_bad = core_report._verify_lamp_plan_ies(plan, plan_path=plan_path)
    assert ies_bad["ok"] is False and ies_bad["code"] == "ies_sha_mismatch"


def test_delivery_reads_only_same_run_and_does_not_use_global_candidates(
    tmp_path: Path, monkeypatch
) -> None:
    app.WORK = tmp_path / "work"
    app.WORK.mkdir(parents=True, exist_ok=True)
    (app.WORK / "lamp_candidates.json").write_text(
        json.dumps({"items": [{
            "model": "OLD_MODEL", "sku": "old", "ies_sha256": "0" * 64,
            "manufacturer": "OLD_VENDOR", "power_w": 999, "flux_lm": 99999,
            "cct_k": 9999, "cri": 1,
        }]}),
        encoding="utf-8",
    )
    (app.WORK / "report.json").write_text('{"avg_lx": 1}', encoding="utf-8")
    (app.WORK / "ir.json").write_text("{}", encoding="utf-8")
    (app.WORK / "overlay.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>', encoding="utf-8")

    run_id = app._ensure_run({"inputs": {}}, kind="identity_closure")
    art = app._run_artifact_dir(run_id)
    ies = art / "real.ies"
    ies.write_bytes(_plan_bytes())
    import hashlib
    sha = hashlib.sha256(_plan_bytes()).hexdigest()
    plan = {"groups": [{
        "id": "g-real", "model": "REAL-MODEL", "sku": "real-sku", "count": 3,
        "ies_path": str(ies), "ies_sha256": sha,
    }]}
    (art / "lamp_plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    (art / "report.json").write_text(json.dumps({
        "luminaire_types": [{"model": "MODEL-A", "count": 1}],
        "luminaire_count": 1,
    }, ensure_ascii=False), encoding="utf-8")
    evo = art / "room.evo"
    with zipfile.ZipFile(evo, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Project/ProjectData/ProjectData.dat", "ISO-10303-21;\nENDSEC;")

    result = app._build_delivery(run_id, str(evo), None, "identity closure")
    assert result["ok"] is True
    assert result["complete"] is False
    assert any("报告灯具身份" in m["what"] for m in result["missing"])
    identity = result.get("lamp_identity")
    if isinstance(identity, dict):
        assert identity["items"][0]["model"] == "REAL-MODEL"

    with zipfile.ZipFile(result["zip"]) as zf:
        html = zf.read("方案报告.html").decode("utf-8")
        note = zf.read("方案说明.md").decode("utf-8")
        assert "OLD_MODEL" not in html and "OLD_VENDOR" not in html
        assert "REAL-MODEL" in html and "3" in html
        assert "缺失/未验证" in html and "候选文件缺失" in note


@pytest.mark.skipif(
    not (REAL_PLAN.is_file() and REAL_EVO.is_file() and REAL_PDF.is_file()),
    reason="本机缺少 run-b39216a60b 真实产物",
)
def test_real_run_identity_closure_offline(tmp_path: Path) -> None:
    pdf_tool = STANDALONE / "tools" / "report.py"
    out_json = tmp_path / "report.json"
    out_html = tmp_path / "report.html"
    proc = subprocess.run(
        [sys.executable, str(pdf_tool), "--pdf", str(REAL_PDF),
         "--out-json", str(out_json), "--out-html", str(out_html)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    assert proc.returncode == 0, proc.stderr[-1000:]
    report = json.loads(out_json.read_text(encoding="utf-8"))
    report_models = [row["model"] for row in report["luminaire_types"]]
    assert report_models == [model for model, _count, _fp in EXPECTED]
    assert all(model != "Opple" for model in report_models)

    plan = json.loads(REAL_PLAN.read_text(encoding="utf-8"))
    identity = core_report._lamp_identity_from_plan(plan, None, run_id="run-b39216a60b")
    assert identity["totals"]["model_count"] == 2
    assert identity["totals"]["count"] == 28
    assert [item["model"] for item in identity["items"]] == [e[0] for e in EXPECTED]
    assert [item["count"] for item in identity["items"]] == [e[1] for e in EXPECTED]
    assert [item["ies_sha256"][:8] for item in identity["items"]] == [e[2] for e in EXPECTED]
    assert all(item["metadata_status"] == "missing_candidate_file" for item in identity["items"])

    report_check = core_report._lamp_report_verify(plan, report)
    assert report_check["ok"] is True
    ies_check = core_report._verify_lamp_plan_ies(plan, plan_path=REAL_PLAN)
    assert ies_check["ok"] is True

    evo_check = core_report.inspect_evo_fast(
        REAL_EVO, expected_count=28, expected_lamp_plan=plan
    )
    assert evo_check["verify"]["ok"] is True
    assert evo_check["prototype_count"] == 2
    assert evo_check["luminaire_count"] == 28
    assert all(not p.get("is_placeholder") for p in evo_check["prototypes"])
