# -*- coding: utf-8 -*-
"""v1.4.0 验收测试：POST /api/meta/self_correct 有界自纠偏与不覆写确认产物门禁。"""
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


def _make_nonconvergent_ir() -> dict:
    return {
        "schema_version": "0.1",
        "storeys": [
            {
                "level": 1,
                "spaces": [
                    {
                        "id": "R1",
                        "name": "不可收敛测试室",
                        "ceil_h": 3.5,
                        "polygon": [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]],
                        "area_m2": 100.0,
                        "luminaires": [
                            {"id": "L1", "symbol": "TINY-1", "kind": "point", "x": 3.0, "y": 5.0, "z": 3.5, "flux": 100.0},
                            {"id": "L2", "symbol": "TINY-1", "kind": "point", "x": 7.0, "y": 5.0, "z": 3.5, "flux": 100.0},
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


def test_self_correct_api_stops_bounded_and_never_overwrites_confirmed_artifacts(srv) -> None:
    s, _, app = srv
    port = s.server_address[1]
    rid = app._ensure_run({}, kind="v140_test")
    art = app._run_artifact_dir(rid)

    ir_bytes = json.dumps(_make_nonconvergent_ir(), ensure_ascii=False).encode("utf-8")
    lp_bytes = json.dumps({"kind": "lamp_plan", "groups": [{"id": "g1", "symbol": "TINY-1"}]}, ensure_ascii=False).encode("utf-8")
    (art / "ir.json").write_bytes(ir_bytes)
    (art / "lamp_plan.json").write_bytes(lp_bytes)

    c, res = _post(port, "/api/meta/self_correct", {"run_id": rid, "target_lx": 500.0, "target_u0": 0.60})
    assert c == 200 and res["ok"] is True
    assert res["rounds_executed"] <= 3
    assert res["escalated_to_l2"] is True
    assert len(res["l2_proposals"]) >= 2
    assert res["applied"] is False and res["requires_confirmation"] is True
    assert (art / "diagnosis_trace.json").is_file()

    # 铁律：未确认不覆写已确认产物
    assert (art / "ir.json").read_bytes() == ir_bytes
    assert (art / "lamp_plan.json").read_bytes() == lp_bytes
