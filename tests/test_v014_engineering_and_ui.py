# -*- coding: utf-8 -*-
"""v0.14.0 回归门禁：大文件模块体量门禁 + 前端续跑/交接包/资产卡接线与 HTTP 端到端测试。"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STANDALONE = ROOT / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402
import core  # noqa: E402

sys.path.insert(0, str(STANDALONE / "tools"))
from build_ui import build_ui  # noqa: E402


def test_active_server_modules_under_800_lines() -> None:
    """Task 5.1：除旧 tkinter 兼容壳 app_tk.py 外，所有现役服务端模块严格 <= 800 行。"""
    oversized: list[str] = []
    for py in sorted(STANDALONE.glob("*.py")):
        if py.name == "app_tk.py":
            continue
        lines = len(py.read_text(encoding="utf-8").splitlines())
        if lines > 800:
            oversized.append(f"{py.name}: {lines}L")
    assert not oversized, f"发现超过 800 行的现役模块：{oversized}"


def test_v014_ui_ids_and_js_syntax(tmp_path: Path) -> None:
    out_html = tmp_path / "ui.html"
    build_ui(STANDALONE / "ui_src", out_html)
    text = out_html.read_text(encoding="utf-8")
    for eid in (
        "resume-bar",
        "btn-resume-now",
        "btn-resume-plan",
        "resume-detail",
        "toggle-handoff",
        "panel-handoff",
        "btn-handoff-export",
        "handoff-evo",
        "handoff-pdf",
        "btn-handoff-ingest",
        "deliver-assets",
    ):
        assert f'id="{eid}"' in text, f"ui.html 缺少元素 #{eid}"
    assert len(re.findall(r'\bid="deliver-assets"', text)) == 1

    js = text.split("<script>", 1)[1].split("</script>", 1)[0]
    js_file = tmp_path / "ui.js"
    js_file.write_text(js, encoding="utf-8")
    chk = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
    assert chk.returncode == 0, chk.stderr


def _http_json(url: str, *, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with opener.open(req, timeout=15) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def test_v014_http_handoff_resume_and_deliver_assets(tmp_path: Path, monkeypatch) -> None:
    core._ensure_optiflow_summary()
    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    monkeypatch.setattr(app, "TOKEN", "")
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        rid = app._ensure_run({}, kind="handoff_export")
        art_dir = app._run_artifact_dir(rid)
        ir_path = art_dir / "ir.json"
        ir_path.write_text(json.dumps({
            "schema_version": "0.1",
            "project": {"name": "v014_test", "units": "m"},
            "storeys": [{"level": 1, "spaces": [{
                "id": "R1", "name": "会议室", "ceil_h": 3.0,
                "polygon": [[0, 0], [8, 0], [8, 6], [0, 6]],
                "luminaires": [{"id": "L1", "symbol": "C1-1", "kind": "point", "x": 2.0, "y": 3.0, "z": 3.0}],
                "furniture": [],
            }]}],
        }, ensure_ascii=False), encoding="utf-8")
        stf_copy = art_dir / "room.stf"
        stf_copy.write_text(core.build_stf("会议室", [[0, 0], [8, 0], [8, 6], [0, 6]], 3.0, []), encoding="utf-8")
        (art_dir / "stf_luminaires.json").write_text(json.dumps({"lamps": []}, ensure_ascii=False), encoding="utf-8")
        app._note_action(
            rid,
            stage="inputs_ready",
            artifacts=[
                {"key": "ir", "path": str(ir_path), "source": "input", "step": "parse"},
                {"key": "stf", "path": str(stf_copy), "source": "input", "step": "inputs"},
            ],
        )

        st, res_plan = _http_json(f"http://127.0.0.1:{port}/api/workflows/{rid}/resume")
        assert st == 200 and res_plan.get("ok") is True
        assert res_plan.get("can_resume") is True
        assert [s["id"] for s in (res_plan.get("steps") or [])] == [
            "parse_inputs", "import_stf", "replace_from_plan", "calc_objects", "calculate_report"
        ]

        st, h_exp = _http_json(
            f"http://127.0.0.1:{port}/api/handoff/export",
            method="POST",
            body={"run_id": rid},
        )
        assert st == 200 and h_exp.get("ok") is True
        assert Path(h_exp["zip_path"]).is_file()
        assert Path(h_exp["task_md_path"]).is_file()

        # 构造一个最小 .evo 经 /api/handoff/ingest 回传入库，验证 revision & assets SHA-256
        evo = tmp_path / "external.evo"
        with zipfile.ZipFile(evo, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(
                "Project/ProjectData/ProjectData.dat",
                "ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n"
                "#1 = Space (1, 'Room-1', (#99));\n"
                "#2 = LuminaireElement (1, 'l-1', (0,0,0), #1, #2, #3);\n"
                "ENDSEC;\nEND-ISO-10303-21;\n",
            )
        st, h_ing = _http_json(
            f"http://127.0.0.1:{port}/api/handoff/ingest",
            method="POST",
            body={"run_id": rid, "evo": str(evo)},
        )
        assert st == 200 and h_ing.get("ok") is True
        assert h_ing.get("revision") == "V1"
        assert "evo" in (h_ing.get("assets") or {})

        st, deliv = _http_json(
            f"http://127.0.0.1:{port}/api/deliver",
            method="POST",
            body={"run_id": rid, "evo": str(evo)},
        )
        assert st == 200 and deliv.get("ok") is True
        assert deliv.get("revision") == "V2"
        assert deliv.get("manifest_sha256", {}).get("files")
    finally:
        srv.shutdown()
        srv.server_close()
