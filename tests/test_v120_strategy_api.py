# -*- coding: utf-8 -*-
"""v1.2.0 验收测试：POST /api/meta/strategy 策略画像路由与 strategy_profile.json 落盘。"""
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


def _make_ir() -> dict:
    return {
        "schema_version": "0.1",
        "storeys": [
            {
                "level": 1,
                "spaces": [
                    {
                        "id": "R1",
                        "name": "常规会议室",
                        "ceil_h": 3.0,
                        "polygon": [[0.0, 0.0], [10.0, 0.0], [10.0, 8.0], [0.0, 8.0]],
                        "area_m2": 80.0,
                        "luminaires": [
                            {"id": f"L{i+1}", "symbol": "PANEL-1", "kind": "point", "x": x, "y": y, "z": 3.0}
                            for i, (x, y) in enumerate(
                                [(2.0, 2.0), (5.0, 2.0), (8.0, 2.0), (2.0, 6.0), (5.0, 6.0), (8.0, 6.0)]
                            )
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


def test_meta_strategy_endpoint(srv) -> None:
    s, _, app = srv
    port = s.server_address[1]
    rid = app._ensure_run({}, kind="v120_test")
    art = app._run_artifact_dir(rid)
    (art / "ir.json").write_text(json.dumps(_make_ir()), encoding="utf-8")

    c1, r_energy = _post(port, "/api/meta/strategy", {"run_id": rid, "strategy_id": "energy_strict", "target_lx": 100.0})
    assert c1 == 200 and r_energy["ok"] is True
    assert r_energy["profile"]["id"] == "energy_strict"
    assert r_energy["timings_ms"]["tier0_ms"] < 2.0
    assert (art / "strategy_profile.json").is_file()

    c2, r_acc = _post(port, "/api/meta/strategy", {"run_id": rid, "strategy_id": "accent_commercial", "target_lx": 100.0})
    assert c2 == 200 and r_acc["ok"] is True
    assert r_acc["recommended_candidate_id"] != r_energy["recommended_candidate_id"]
