# -*- coding: utf-8 -*-
"""Task 2.1：壳仓 core.build_eval_plan 与 POST /api/eval_plan 接线测试。"""
from __future__ import annotations

import json
import math
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402
import core  # noqa: E402

core._ensure_optiflow_summary()
from optiflow.geometry import point_in_polygon  # noqa: E402

_REAL_208_IR = Path(r"D:\homework\optiflow-app\standalone\runs\run-cd64e714ee\artifacts\ir.json")
if not _REAL_208_IR.is_file():
    _REAL_208_IR = Path(r"D:\homework\optiflow-app\standalone\work\ir.json")


def _post_json(url: str, payload: dict) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_real_208_ir_eval_plan_surfaces_points_ugr_and_grid(tmp_path: Path) -> None:
    if not _REAL_208_IR.is_file():
        pytest.skip("本机缺少 208 ir.json")
    ir = json.loads(_REAL_208_IR.read_text(encoding="utf-8"))
    furn_by_id = {f["id"]: f for f in ir["storeys"][0]["spaces"][0]["furniture"]}

    out_path = tmp_path / "eval_plan.json"
    res = core.build_eval_plan(_REAL_208_IR, out_path)
    assert res["ok"] is True and out_path.is_file()
    plan = res["plan"]
    assert plan["summary"]["surface_count"] == 2
    assert plan["summary"]["point_count"] == 13
    assert plan["summary"]["ask_count"] == 0
    assert plan["summary"]["excluded_count"] == 10
    assert any("039" in e["id"] and "白板" in e["reason"] for e in plan["excluded"])
    assert len(plan["ugr_points"]) >= 4
    assert plan["room_grid"]["point_count"] > 0

    for pt in plan["points"]:
        poly = furn_by_id[pt["id"]]["polygon"]
        assert point_in_polygon(pt["x"], pt["y"], poly), f"{pt['id']} 代表点落在多边形外"


def test_http_eval_plan_ask_and_fallback(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)
    monkeypatch.setattr(app, "TOKEN", "")

    r_poly = [
        [5.0 + 1.0 * math.cos(2 * math.pi * i / 16), 4.0 + 1.0 * math.sin(2 * math.pi * i / 16)]
        for i in range(16)
    ]
    ir = {
        "storeys": [{
            "name": "1F",
            "spaces": [{
                "id": "R1",
                "name": "R1",
                "polygon": [[0, 0], [10, 0], [10, 8], [0, 8]],
                "luminaires": [{"id": "L1", "x": 5, "y": 4, "z": 3.2}],
                "furniture": [{
                    "id": "ROUND_1",
                    "polygon": r_poly,
                    "bbox": [4.0, 3.0, 6.0, 5.0],
                    "height_m": 0.78,
                }],
            }],
        }]
    }
    ir_file = tmp_path / "ir.json"
    ir_file.write_text(json.dumps(ir, ensure_ascii=False), encoding="utf-8")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        st_bad, body_bad = _post_json(f"http://127.0.0.1:{port}/api/eval_plan", {})
        assert st_bad == 400 and body_bad["code"] == "missing_ir"

        st_ask, body_ask = _post_json(
            f"http://127.0.0.1:{port}/api/eval_plan",
            {"ir": str(ir_file)},
        )
        assert st_ask == 200
        assert body_ask["ok"] is True
        assert Path(body_ask["path"]).is_file()
        assert body_ask["plan"]["summary"]["ask_count"] == 1
        assert "多盖" in body_ask["plan"]["asks"][0]["question"]

        st_fb, body_fb = _post_json(
            f"http://127.0.0.1:{port}/api/eval_plan",
            {"ir": str(ir_file), "resolve_unanswered": "point"},
        )
        assert st_fb == 200
        assert body_fb["plan"]["summary"]["ask_count"] == 0
        assert body_fb["plan"]["summary"]["surface_count"] == 0
        assert body_fb["plan"]["summary"]["point_count"] == 1
        assert body_fb["plan"]["points"][0]["purpose_unconfirmed"] is True
    finally:
        srv.shutdown()
        srv.server_close()
