# -*- coding: utf-8 -*-
"""v1.3.0 验收测试：POST /api/meta/diagnose 物理归因诊断端点。"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from threading import Thread

import pytest

ROOT = Path(__file__).resolve().parents[1]
STANDALONE = ROOT / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))


def _make_ir(lum_count: int = 4) -> dict:
    pts = [(2.0, 1.5), (6.0, 1.5), (2.0, 4.5), (6.0, 4.5)]
    if lum_count == 1:
        pts = [(4.0, 3.0)]
    return {
        "schema_version": "0.1",
        "storeys": [
            {
                "level": 1,
                "spaces": [
                    {
                        "id": "R1",
                        "name": "测试室",
                        "ceil_h": 3.0,
                        "polygon": [[0.0, 0.0], [8.0, 0.0], [8.0, 6.0], [0.0, 6.0]],
                        "area_m2": 48.0,
                        "luminaires": [
                            {"id": f"L{i+1}", "symbol": "PANEL-1", "kind": "point", "x": x, "y": y, "z": 3.0, "flux": 1000.0}
                            for i, (x, y) in enumerate(pts)
                        ],
                    }
                ],
            }
        ],
    }


@pytest.fixture()
def srv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    import app
    import core

    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(core, "BASE", tmp_path)
    monkeypatch.setattr(core, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)
    (tmp_path / "work").mkdir(parents=True, exist_ok=True)

    s = app.Srv(("127.0.0.1", 0), app.Handler)
    t = Thread(target=s.serve_forever, daemon=True)
    t.start()
    yield s, tmp_path, app
    s.shutdown()
    s.server_close()


def _post(port: int, path: str, body: dict) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    r = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_meta_diagnose_endpoint(srv) -> None:
    s, _, app = srv
    port = s.server_address[1]
    rid = app._ensure_run({}, kind="v130_test")
    art = app._run_artifact_dir(rid)
    (art / "ir.json").write_text(json.dumps(_make_ir(1)), encoding="utf-8")

    c, res = _post(port, "/api/meta/diagnose", {"run_id": rid, "target_lx": 500.0, "target_u0": 0.60})
    assert c == 200 and res["ok"] is True
    assert "under_illuminated_global" in res["fault_codes"]
    assert (art / "diagnosis_report.json").is_file()
