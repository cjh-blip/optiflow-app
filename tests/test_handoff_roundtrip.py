# -*- coding: utf-8 -*-
"""Task 3.3：双模标准交接包 ZIP 导出与外部复算 .evo/.pdf 回传验收入库测试。"""
from __future__ import annotations

import hashlib
import json
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402
import core  # noqa: E402

_REAL_208_IR = STANDALONE / "runs" / "run-cd64e714ee" / "artifacts" / "ir.json"
if not _REAL_208_IR.is_file():
    _REAL_208_IR = STANDALONE / "work" / "ir.json"
_REAL_EVO = STANDALONE / "runs" / "run-cd64e714ee" / "artifacts" / "room.evo"
_SAMPLE_PDF = HERE / "tests" / "fixtures" / "sample_report.pdf"
_REAL_IES_DIR = STANDALONE / "optiflow_repo" / "assets" / "ies"


def _post_json(url: str, payload: dict) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _isolate_app(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)
    monkeypatch.setattr(app, "TOKEN", "")


def test_handoff_export_zip_contains_task_md_ies_and_sha256(tmp_path: Path, monkeypatch) -> None:
    _isolate_app(tmp_path, monkeypatch)

    ies_candidates = sorted(_REAL_IES_DIR.glob("*.ies")) if _REAL_IES_DIR.is_dir() else []
    if ies_candidates:
        ies_file = ies_candidates[0]
    else:
        ies_file = tmp_path / "demo.ies"
        ies_file.write_text("IESNA:LM-63-2002\nTILT=NONE\n", encoding="utf-8")
    ies_sha = hashlib.sha256(ies_file.read_bytes()).hexdigest()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        run_id = app._ensure_run({}, kind="handoff_export")
        art_dir = app._run_artifact_dir(run_id)

        if _REAL_208_IR.is_file():
            ir_data = json.loads(_REAL_208_IR.read_text(encoding="utf-8"))
        else:
            ir_data = {
                "schema_version": "0.1",
                "project": {"name": "demo", "source": {}, "units": "m"},
                "storeys": [{
                    "level": 1,
                    "spaces": [{
                        "id": "R1",
                        "name": "R1",
                        "ceil_h": 3.0,
                        "polygon": [[0, 0], [8, 0], [8, 6], [0, 6]],
                        "luminaires": [{"symbol": "C-0", "x": 4.0, "y": 3.0, "z": 3.0, "catalog_match": True}],
                        "furniture": [],
                    }],
                }],
            }
        ir_path = art_dir / "ir.json"
        ir_path.write_text(json.dumps(ir_data, ensure_ascii=False), encoding="utf-8")
        (art_dir / "room.stf").write_text("[VERSION]\nSTFF=1.0\n", encoding="utf-8")
        core.build_eval_plan(ir_path, art_dir / "eval_plan.json")
        (art_dir / "lamp_plan.json").write_text(
            json.dumps({
                "kind": "lamp_plan",
                "groups": [{
                    "space": "R1",
                    "symbol": "CIRCLE-r7.6",
                    "model": "DEMO-33W",
                    "count": 16,
                    "ies_path": str(ies_file),
                    "ies_sha256": ies_sha,
                }],
                "total_count": 16,
            }, ensure_ascii=False),
            encoding="utf-8",
        )

        st, body = _post_json(
            f"http://127.0.0.1:{port}/api/handoff/export",
            {"run_id": run_id, "note": "请核对 UGR 观察点与分区挂高"},
        )
        assert st == 200 and body["ok"] is True
        zip_path = Path(body["zip_path"])
        assert zip_path.is_file()

        with zipfile.ZipFile(zip_path, "r") as zf:
            names = set(zf.namelist())
            assert {"room.stf", "ir.json", "eval_plan.json", "lamp_plan.json", "task.md", "manifest_sha256.json"}.issubset(names)
            assert f"ies/{ies_file.name}" in names
            task_md = zf.read("task.md").decode("utf-8")
            assert "DEMO-33W" in task_md
            assert ies_sha[:8] in task_md
            assert "POST /api/handoff/ingest" in task_md

            msha = json.loads(zf.read("manifest_sha256.json").decode("utf-8"))
            for item in msha["files"]:
                raw = zf.read(item["path"])
                assert len(raw) == item["bytes"]
                assert hashlib.sha256(raw).hexdigest() == item["sha256"]
    finally:
        srv.shutdown()
        srv.server_close()


def test_handoff_ingest_real_evo_pdf_and_quantity_mismatch(tmp_path: Path, monkeypatch) -> None:
    if not _REAL_EVO.is_file() or not _SAMPLE_PDF.is_file():
        pytest.skip("本机缺少 room.evo 或 sample_report.pdf 测试资产")
    _isolate_app(tmp_path, monkeypatch)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        # 1) 数量一致（28 vs 28）+ PDF 抽数闭环
        run_ok = app._ensure_run({}, kind="handoff_ingest")
        st1, b1 = _post_json(
            f"http://127.0.0.1:{port}/api/handoff/ingest",
            {"run_id": run_ok, "evo": str(_REAL_EVO), "pdf": str(_SAMPLE_PDF), "expected_count": 28},
        )
        assert st1 == 200 and b1["ok"] is True
        assert b1["quantity_mismatch"] is False
        assert b1["evo_check"]["luminaire_count"] == 28
        assert b1["report"]["ok"] is True
        assert Path(b1["manifest_sha256_path"]).is_file()

        manifest_sha = json.loads(Path(b1["manifest_sha256_path"]).read_text(encoding="utf-8"))
        for key in ("evo", "pdf", "report_json"):
            meta = manifest_sha["assets"][key]
            assert hashlib.sha256(Path(meta["path"]).read_bytes()).hexdigest() == meta["sha256"]

        snap = app._workflow().status(run_ok)
        sources = {a["source"] for a in snap["artifacts"]}
        assert {"dialux_project", "dialux_report", "report"}.issubset(sources)

        # 2) 数量不符（28 vs 26）明确标出 QuantityMismatch
        run_bad = app._ensure_run({}, kind="handoff_ingest")
        st2, b2 = _post_json(
            f"http://127.0.0.1:{port}/api/handoff/ingest",
            {"run_id": run_bad, "evo": str(_REAL_EVO), "expected_count": 26},
        )
        assert st2 == 200 and b2["ok"] is True
        assert b2["quantity_mismatch"] is True
        assert b2["evo_check"]["verify"]["code"] == "QuantityMismatch"
    finally:
        srv.shutdown()
        srv.server_close()
