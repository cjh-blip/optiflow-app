# -*- coding: utf-8 -*-
"""Task 2.4：壳仓 core.py / app.py interior.json 合并、分区挂高 Z 与 STF 反射比接线测试。"""
from __future__ import annotations

import json
import re
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402
import core  # noqa: E402


def _post_json(url: str, payload: dict) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _sample_ir() -> dict:
    return {
        "schema_version": "0.1",
        "project": {"name": "demo-512", "source": {}, "units": "m"},
        "storeys": [
            {
                "level": 1,
                "spaces": [
                    {
                        "id": "R1",
                        "name": "主会议室",
                        "ceil_h": 3.18,
                        "polygon": [[0, 0], [10, 0], [10, 8], [0, 8]],
                        "luminaires": [
                            {"symbol": "L1", "x": 2.0, "y": 4.0, "z": 3.18, "kind": "point", "catalog_match": True},
                            {"symbol": "L2", "x": 7.0, "y": 4.0, "z": 3.18, "kind": "linear", "catalog_match": True},
                        ],
                    }
                ],
            }
        ],
    }


def test_core_stf_rooms_zoned_z_reflectances_and_legacy_compat() -> None:
    legacy = _sample_ir()
    rooms_legacy = core.stf_rooms_from_ir(legacy)
    assert "reflectances" not in rooms_legacy[0]
    stf_legacy = core.build_stf_rooms(rooms_legacy)
    assert not re.search(r"^R_(Ceiling|Wall|Floor)=", stf_legacy, flags=re.MULTILINE)
    assert "Height=3.18" in stf_legacy

    zoned = _sample_ir()
    sp = zoned["storeys"][0]["spaces"][0]
    sp["ceiling_zones"] = [
        {"id": "Z_LOW", "polygon": [[0, 0], [4, 0], [4, 8], [0, 8]], "height_m": 2.76},
        {"id": "Z_HIGH", "polygon": [[4, 0], [10, 0], [10, 8], [4, 8]], "height_m": 3.18},
    ]
    sp["surface_reflectances"] = {"ceiling": 0.70, "wall": 0.50, "floor": 0.20}
    sp["luminaires"][0]["rotation"] = [0.0, 0.0, 45.0]

    rooms_zoned = core.stf_rooms_from_ir(zoned)
    stf_zoned = core.build_stf_rooms(rooms_zoned)
    assert "R_Ceiling=0.7" in stf_zoned
    assert "R_Wall=0.5" in stf_zoned
    assert "R_Floor=0.2" in stf_zoned
    assert "Lum1.Pos=2 4 2.76" in stf_zoned
    assert "Lum1.Rot=0 0 45" in stf_zoned
    assert "Lum2.Pos=7 4 3.18" in stf_zoned


def test_http_interior_merge_and_make_inputs(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)
    monkeypatch.setattr(app, "TOKEN", "")

    ir_file = tmp_path / "ir.json"
    ir_file.write_text(json.dumps(_sample_ir(), ensure_ascii=False), encoding="utf-8")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        st_bad, b_bad = _post_json(
            f"http://127.0.0.1:{port}/api/interior/merge",
            {"ir": str(ir_file), "interior": {"surface_reflectances": {"ceiling": 1.5}}},
        )
        assert st_bad == 400 and b_bad["code"] == "invalid_interior"

        st_ok, b_ok = _post_json(
            f"http://127.0.0.1:{port}/api/interior/merge",
            {
                "ir": str(ir_file),
                "interior": {
                    "openings": [{"name": "W1", "kind": "window", "width_m": 2.0, "reflectance": 0.04, "opaque": True}],
                    "ceiling_zones": [
                        {"id": "LOW", "polygon": [[0, 0], [4, 0], [4, 8], [0, 8]], "height_m": 2.76},
                        {"id": "HIGH", "polygon": [[4, 0], [10, 0], [10, 8], [4, 8]], "height_m": 3.18},
                    ],
                    "surface_reflectances": {"ceiling": 0.70, "wall": 0.50, "floor": 0.20, "window_no_daylight": 0.04},
                },
            },
        )
        assert st_ok == 200 and b_ok["ok"] is True
        assert b_ok["summary"]["openings"] == 1
        assert b_ok["summary"]["ceiling_zones"] == 2
        assert b_ok["summary"]["z_levels"] == [2.76, 3.18]
        assert Path(b_ok["ir_path"]).with_name("ir_base.json").is_file()

        out_dir = tmp_path / "inputs_out"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "interior.json").write_text(
            Path(b_ok["interior_path"]).read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        monkeypatch.setattr(core, "_run", lambda args: {"code": 0, "out": "", "err": ""})
        mi = core.make_inputs(str(ir_file), out_dir)
        assert mi["ok"] is True
        assert mi["interior_applied"] is True
        stf_text = Path(mi["stf"]).read_text(encoding="utf-8")
        assert "R_Ceiling=0.7" in stf_text
        assert "Lum1.Pos=2 4 2.76" in stf_text
        assert "Lum2.Pos=7 4 3.18" in stf_text
    finally:
        srv.shutdown()
        srv.server_close()
