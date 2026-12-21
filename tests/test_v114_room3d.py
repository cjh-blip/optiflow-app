# -*- coding: utf-8 -*-
"""v1.14.0 门禁：离线 Room3D 静态托管、Cookie ES 模块鉴权、IR/STF 入库闭环与主界面接线。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SA = ROOT / "standalone"
ROOM3D = SA / "room3d"

if str(SA) not in sys.path:
    sys.path.insert(0, str(SA))


def _sample_room3d_ir() -> dict:
    return {
        "schema_version": "0.1",
        "project": {
            "name": "v114_test_meeting",
            "source": {"editor": "guangshu-room3d-proto"},
            "units": "m",
        },
        "storeys": [
            {
                "level": 0,
                "elevation": 0,
                "name": "1F",
                "spaces": [
                    {
                        "id": "R1",
                        "name": "测试会议室8x6",
                        "polygon": [[0.0, 0.0], [8.0, 0.0], [8.0, 6.0], [0.0, 6.0]],
                        "area_m2": 48.0,
                        "ceil_h": 3.4,
                        "elevation": 0,
                        "workplane_m": 0.75,
                        "ceil_reflect": 0.7,
                        "wall_reflect": 0.5,
                        "floor_reflect": 0.2,
                        "surface_reflectances": {"ceiling": 0.7, "wall": 0.5, "floor": 0.2},
                        "openings": [
                            {
                                "name": "门-1",
                                "kind": "door",
                                "center": [1.5, 0.0],
                                "width_m": 1.0,
                                "height": 2.1,
                                "sill_h": 0,
                                "rotation": 0,
                            }
                        ],
                        "furniture": [
                            {
                                "id": "F1",
                                "room_id": "R1",
                                "name": "200x100_Konferenz",
                                "polygon": [[3.0, 2.5], [5.0, 2.5], [5.0, 3.5], [3.0, 3.5]],
                                "bbox": [3.0, 2.5, 5.0, 3.5],
                                "area_m2": 2.0,
                                "kind": "table",
                                "height_m": 0.715,
                                "rotation": 0,
                                "confidence": 1.0,
                                "dims_m": [2.0, 1.0, 0.715],
                                "center_m": [4.0, 3.0, 0.3575],
                                "min_z_m": 0.0,
                                "pivot_frac_xy": [0.0, 0.0],
                                "placement_pos_m": [4.0, 3.0, 0.0],
                                "m3d_category": "Moebel",
                                "m3d_subcategory": "Tische",
                                "m3d_file": "200x100_Konferenz.m3d",
                            },
                            {
                                "id": "F2",
                                "room_id": "R1",
                                "name": "120x200_2Tueren",
                                "polygon": [[0.9, 5.48], [2.1, 5.48], [2.1, 5.98], [0.9, 5.98]],
                                "bbox": [0.9, 5.48, 2.1, 5.98],
                                "area_m2": 0.6,
                                "kind": "cabinet",
                                "height_m": 2.0,
                                "rotation": 0,
                                "confidence": 1.0,
                                "dims_m": [1.2, 0.5, 2.0],
                                "center_m": [1.5, 5.73, 1.0],
                                "min_z_m": 0.0,
                                "pivot_frac_xy": [0.5, -0.5],
                                "placement_pos_m": [0.9, 5.98, 0.0],
                                "m3d_category": "Moebel",
                                "m3d_subcategory": "Schraenke",
                                "m3d_file": "120x200_2Tueren.m3d",
                            },
                        ],
                        "luminaires": [
                            {
                                "id": f"L{j * 4 + i + 1}",
                                "symbol": "PANEL600",
                                "x": 1.0 + i * 2.0,
                                "y": 1.0 + j * 2.0,
                                "z": 3.4,
                                "catalog_match": False,
                                "kind": "area",
                                "dims": {"w_mm": 600.0, "h_mm": 600.0},
                                "mount": "recessed",
                                "rotation": [0, 0, 0],
                                "params": {
                                    "flux_lm": 3000.0,
                                    "power_w": 30.0,
                                    "tilt_deg": 0.0,
                                    "c0_deg": 0.0,
                                    "dimming": 1.0,
                                },
                            }
                            for j in range(3)
                            for i in range(4)
                        ],
                    }
                ],
            }
        ],
        "_meta": {"rooms": 1, "luminaires": 12, "rooms_closed": 1, "workplane_m": 0.75},
    }


def _http_req(url: str, *, method: str = "GET", headers: dict | None = None, body: dict | None = None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = dict(headers or {})
    if body is not None:
        req_headers.setdefault("content-type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with opener.open(req, timeout=15) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers.items()), exc.read()


def test_room3d_line_counts_and_assets() -> None:
    for py_name in ("app_room3d.py", "app_routes_ext.py", "app_http.py"):
        lines = len((SA / py_name).read_text("utf-8").splitlines())
        assert lines <= 800, f"{py_name} 超过 800 行限制（当前 {lines} 行）"

    for rel in (
        "index.html",
        "style.css",
        "vendor/three.module.js",
        "vendor/three.core.js",
        "data/furniture_presets.json",
        "js/app.js",
    ):
        assert (ROOM3D / rel).is_file(), f"缺少 Room3D 运行资产: {rel}"

    presets = json.loads((ROOM3D / "data" / "furniture_presets.json").read_text("utf-8"))
    assert presets["count"] == 171 and len(presets["items"]) == 171

    ui_html = (SA / "ui.html").read_text("utf-8")
    for marker in (
        'id="nav-room3d"',
        'id="gs-room3d-page"',
        'id="room3d-frame"',
        'id="btn-open-room3d"',
        'id="menu-open-room3d"',
    ):
        assert marker in ui_html, f"ui.html 缺少 {marker}"

    chk = subprocess.run(
        [sys.executable, str(SA / "tools" / "build_ui.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert chk.returncode == 0, chk.stderr


@pytest.fixture()
def room3d_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    os.environ.setdefault("GUANGSHU_OPTIFLOW", r"D:\dev\OptiFlow")
    import app as app_mod
    import app_http
    from app_ctx import _ap

    base = tmp_path / "gs_base"
    work = base / "work"
    runs = base / "runs"
    work.mkdir(parents=True, exist_ok=True)
    runs.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("GUANGSHU_HOME", str(base))
    monkeypatch.setattr(_ap, "BASE", base)
    monkeypatch.setattr(_ap, "WORK", work)
    monkeypatch.setattr(_ap, "TOKEN", "test-secret-token")
    monkeypatch.setattr(_ap, "_PLATFORM", None)
    monkeypatch.setattr(app_mod, "BASE", base)
    monkeypatch.setattr(app_mod, "WORK", work)
    monkeypatch.setattr(app_mod, "TOKEN", "test-secret-token")
    monkeypatch.setattr(app_mod, "_PLATFORM", None)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), app_http.Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{port}", base
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=3)


def test_room3d_static_cookie_auth_and_traversal_guard(room3d_server) -> None:
    url, _ = room3d_server

    # 无凭据应 401
    code, _, _ = _http_req(f"{url}/room3d/")
    assert code == 401

    # 带 ?t= 打开首页应 200 并下发 HttpOnly gs_token Cookie
    code, hdrs, body = _http_req(f"{url}/room3d/?embedded=1&t=test-secret-token")
    assert code == 200
    assert b"btn-sync-guangshu" in body
    set_cookie = hdrs.get("set-cookie") or hdrs.get("Set-Cookie") or ""
    assert "gs_token=test-secret-token" in set_cookie
    assert "HttpOnly" in set_cookie

    # 后续 ES 模块/JSON 仅凭 Cookie 即可通过鉴权且 MIME 正确
    cookie_hdr = {"Cookie": "gs_token=test-secret-token"}
    for sub, expected_mime in (
        ("/room3d/js/app.js", "javascript"),
        ("/room3d/vendor/three.module.js", "javascript"),
        ("/room3d/data/furniture_presets.json", "json"),
    ):
        c, h, b = _http_req(f"{url}{sub}", headers=cookie_hdr)
        assert c == 200, f"{sub} 返回 {c}"
        ct = (h.get("content-type") or h.get("Content-Type") or "").lower()
        assert expected_mime in ct, f"{sub} MIME 错误: {ct}"
        assert len(b) > 100

    # 路径穿越防护
    code, _, _ = _http_req(f"{url}/room3d/../../version.py", headers=cookie_hdr)
    assert code == 404


def test_room3d_save_scene_overlay_and_meta_interop(room3d_server) -> None:
    url, _ = room3d_server
    auth = {"Authorization": "Bearer test-secret-token"}

    ir_in = _sample_room3d_ir()
    code, _, raw = _http_req(
        f"{url}/api/room3d/save",
        method="POST",
        headers=auth,
        body={"ir": ir_in, "name": "测试会议室8x6"},
    )
    assert code == 200, raw.decode("utf-8", "replace")
    saved = json.loads(raw.decode("utf-8"))
    assert saved["ok"] is True
    rid = saved["run_id"]
    assert rid.startswith("run-")
    assert saved["summary"]["room"]["area_m2"] == 48.0
    assert saved["summary"]["luminaires"]["total"] == 12
    assert saved["summary"]["furniture"]["count"] == 2

    stf_path = Path(saved["inputs"]["stf"])
    assert stf_path.is_file()
    stf_text = stf_path.read_text("utf-8")
    assert "R_Ceiling=0.7" in stf_text
    assert "GS_SRC_PANEL600" in stf_text
    assert "NrLums=12" in stf_text

    ov_path = Path(saved["overlay"]["path"])
    assert ov_path.is_file()
    code_ov, _, ov_raw = _http_req(f"{url}/file/runs/{rid}/artifacts/overlay.svg", headers=auth)
    assert code_ov == 200
    assert b"<svg" in ov_raw and b"<polygon" in ov_raw

    # 回读 /api/room3d/scene
    code_sc, _, sc_raw = _http_req(f"{url}/api/room3d/scene?run_id={rid}", headers=auth)
    assert code_sc == 200, sc_raw.decode("utf-8", "replace")
    sc = json.loads(sc_raw.decode("utf-8"))
    assert sc["ok"] is True
    sp = sc["ir"]["storeys"][0]["spaces"][0]
    assert len(sp["polygon"]) == 4
    assert len(sp["furniture"]) == 2
    assert len(sp["luminaires"]) == 12

    # 互通 /api/meta/scene3d
    code_m, _, m_raw = _http_req(f"{url}/api/meta/scene3d?run_id={rid}", headers=auth)
    assert code_m == 200, m_raw.decode("utf-8", "replace")
    meta = json.loads(m_raw.decode("utf-8"))
    assert meta["ok"] is True
    assert meta["area_m2"] == 48.0
    assert len(meta["luminaires"]) == 12
