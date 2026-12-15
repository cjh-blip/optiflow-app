# -*- coding: utf-8 -*-
"""v0.13.0 回归门禁：场景智能分流 + 家具库自动装填 + 一键快速选灯端到端测试。"""
from __future__ import annotations

import json
import re
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STANDALONE = ROOT / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402
import core  # noqa: E402

sys.path.insert(0, str(STANDALONE / "tools"))
from build_ui import build_ui  # noqa: E402


def _make_evo(path: Path, *, space_count: int = 1, furniture_count: int = 0, lum_count: int = 12) -> Path:
    lines = ["ISO-10303-21;", "HEADER;", "ENDSEC;", "DATA;"]
    oid = 1
    for i in range(1, space_count + 1):
        lines.append(f"#{oid} = Space ({i}, 'Room-{i}', (#99));")
        oid += 1
    for i in range(1, lum_count + 1):
        lines.append(f"#{oid} = LuminaireElement ({i}, 'l-{i}', (0,0,0), #1, #2, #3);")
        oid += 1
    for i in range(1, furniture_count + 1):
        lines.append(f"#{oid} = FurnitureElement ({i}, 'f-{i}', (), #1, #2, #3);")
        oid += 1
    lines.extend(["ENDSEC;", "END-ISO-10303-21;"])
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Project/ProjectData/ProjectData.dat", "\n".join(lines).encode("utf-8"))
    return path


def _make_ir(path: Path, *, multi_group: bool = True) -> Path:
    lums = []
    xs_pt = [0.95, 4.28, 7.62, 10.95]
    ys_pt = [0.96, 3.00, 5.05, 7.09]
    idx = 0
    for y in ys_pt:
        for x in xs_pt:
            idx += 1
            lums.append({
                "id": f"LUM_PT_{idx}",
                "symbol": f"CIRCLE-r7.6-{idx}",
                "kind": "point",
                "x": x,
                "y": y,
                "z": 3.98,
            })
    if multi_group:
        for y in ys_pt:
            for x in [2.61, 5.95, 9.29]:
                idx += 1
                lums.append({
                    "id": f"LUM_LN_{idx}",
                    "symbol": f"RECT-1555-{idx}",
                    "kind": "linear",
                    "x": x,
                    "y": y,
                    "z": 3.98,
                })
    ir = {
        "schema_version": "0.1",
        "project": {"name": "v013_test", "units": "m"},
        "storeys": [
            {
                "level": 1,
                "spaces": [
                    {
                        "id": "ROOM_208",
                        "name": "208会议室",
                        "ceil_h": 3.98,
                        "polygon": [[0.0, 0.0], [11.9, 0.0], [11.9, 8.78], [0.0, 8.78]],
                        "luminaires": lums,
                        "furniture": [
                            {"id": "LINEARC_001_E4", "room_id": "ROOM_208", "bbox": [11.4, 4.2, 11.85, 5.2]},
                            {"id": "DESK_010_E4", "room_id": "ROOM_208", "bbox": [3.5, 4.5, 5.1, 5.3]},
                            {"id": "LINEARC_039_E4", "room_id": "ROOM_208", "bbox": [11.5, 2.0, 11.57, 3.88]},
                        ],
                    }
                ],
            }
        ],
    }
    path.write_text(json.dumps(ir, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _post(url: str, payload: dict) -> tuple[int, dict]:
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


def test_http_evo_inspect_scene_routing_and_furniture_match(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "TOKEN", "")
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    app._PLATFORM = None

    evo_with_furn = _make_evo(tmp_path / "with_furn.evo", space_count=1, furniture_count=13)
    evo_no_furn = _make_evo(tmp_path / "no_furn.evo", space_count=1, furniture_count=0)
    evo_empty = _make_evo(tmp_path / "empty.evo", space_count=0, furniture_count=0, lum_count=0)
    ir_path = _make_ir(tmp_path / "ir.json")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        st1, b1 = _post(f"http://127.0.0.1:{port}/api/evo/inspect", {"evo": str(evo_with_furn)})
        assert st1 == 200
        assert b1["furniture_count"] == 13
        assert b1["has_furniture"] is True
        assert b1["scene_routing"]["mode"] == "reuse_evo_with_furniture"
        assert b1["scene_routing"]["skip_furniture"] is True

        st2, b2 = _post(f"http://127.0.0.1:{port}/api/evo/inspect", {"evo": str(evo_no_furn)})
        assert st2 == 200
        assert b2["furniture_count"] == 0
        assert b2["has_furniture"] is False
        assert b2["scene_routing"]["mode"] == "reuse_evo_empty_furniture"
        assert b2["scene_routing"]["skip_furniture"] is False

        st3, b3 = _post(f"http://127.0.0.1:{port}/api/evo/inspect", {"evo": str(evo_empty)})
        assert st3 == 200
        assert b3["scene_routing"]["mode"] == "build_from_stf"
        assert b3["scene_routing"]["skip_furniture"] is False

        st_m, bm = _post(f"http://127.0.0.1:{port}/api/furniture/match", {"ir_path": str(ir_path)})
        assert st_m == 200
        assert bm["ok"] is True
        assert bm["count"] == 3
        assert Path(bm["plan_path"]).is_file()
        by_id = {x["id"]: x for x in bm["items"]}
        assert by_id["LINEARC_001_E4"]["category"] == "cabinet"
        assert by_id["DESK_010_E4"]["category"] == "table"
        assert 0.68 <= by_id["DESK_010_E4"]["height_m"] <= 0.82
        assert by_id["LINEARC_039_E4"]["category"] == "whiteboard"
        assert by_id["LINEARC_039_E4"]["height_m"] == 1.20
    finally:
        srv.shutdown()
        srv.server_close()
        app._PLATFORM = None


def test_setup_scene_skips_when_evo_has_furniture_and_builds_when_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    app._PLATFORM = None

    ir_path = _make_ir(tmp_path / "ir.json")
    evo_furn = _make_evo(tmp_path / "has_furn.evo", space_count=1, furniture_count=5)

    calls: list[tuple[str, dict]] = []

    def fake_registry(cmd: str, params: dict) -> dict:
        calls.append((cmd, params))
        if cmd == "dialux.real.import_stf":
            stf_p = Path(params["stf"])
            _make_evo(stf_p.with_name("room.evo"), space_count=1, furniture_count=3)
        return {"ok": True}

    monkeypatch.setattr(app, "_registry_call", fake_registry)
    monkeypatch.setattr(app, "_dialux_pids", lambda: [9999])

    # 分支 1：.evo 已有家具 -> 跳过 STF 与家具放置
    res_skip = app._setup_scene(None, evo=str(evo_furn), ir_path=str(ir_path))
    assert res_skip["ok"] is True
    assert res_skip["skipped_furniture"] is True
    assert res_skip["furniture_count"] == 5
    assert calls == []

    # 分支 2：无 .evo -> STF 建房 + 逐件 place_furniture
    monkeypatch.setattr(core, "make_inputs", lambda ir_p, out_dir: {
        "ok": True,
        "stf": str((Path(out_dir) / "room.stf").write_text("[VERSION]\n", encoding="utf-8") and (Path(out_dir) / "room.stf")),
    })
    res_build = app._setup_scene("run-test-scene", evo=None, ir_path=str(ir_path))
    assert res_build["ok"] is True
    assert res_build["skipped_furniture"] is False
    assert res_build["imported_stf"] is True
    assert res_build["furniture_planned"] == 3
    assert res_build["furniture_placed"] == 3
    assert res_build["evo_furniture_count"] == 3
    assert calls[0][0] == "dialux.real.import_stf"
    furn_cmds = [c for c in calls if c[0] == "dialux.real.place_furniture"]
    assert len(furn_cmds) == 3
    app._PLATFORM = None


def test_http_lamps_recommend_adopt_map_and_evaluate(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "TOKEN", "")
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    app._PLATFORM = None

    ir_path = _make_ir(tmp_path / "ir_208.json", multi_group=True)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        st_bad, b_bad = _post(f"http://127.0.0.1:{port}/api/lamps/recommend", {})
        assert st_bad == 400 and b_bad["code"] == "no_ir"

        st_rec, b_rec = _post(
            f"http://127.0.0.1:{port}/api/lamps/recommend",
            {"ir_path": str(ir_path), "target_lx": 500, "u0_min": 0.50, "spacing": 0.8, "top_k": 3},
        )
        assert st_rec == 200
        assert b_rec["ok"] is True
        assert b_rec["group_count"] == 2
        assert len(b_rec["plans"]) == 3

        top = b_rec["plans"][0]
        assert top["total_count"] == 28
        assert len(top["assignments"]) == 2

        # 一键采用 -> /api/lamps/map 必须直接 status == "ok"（不退回 ask）
        st_map, b_map = _post(
            f"http://127.0.0.1:{port}/api/lamps/map",
            {"ir_path": str(ir_path), "skus": top["skus"], "assignments": top["assignments"]},
        )
        assert st_map == 200
        assert b_map["ok"] is True and b_map["status"] == "ok"
        assert b_map["total_count"] == 28
        assert Path(b_map["plan_path"]).is_file()

        # 刷新热力图 / C0 预览 -> /api/photometry/evaluate 成功出双 SVG
        st_ev, b_ev = _post(
            f"http://127.0.0.1:{port}/api/photometry/evaluate",
            {"ir_path": str(ir_path), "lamp_plan": b_map["plan_path"], "spacing": 0.8},
        )
        assert st_ev == 200
        assert b_ev["ok"] is True
        assert b_ev["urls"]["isolux_predicted_svg"].endswith("isolux_predicted.svg")
        assert b_ev["urls"]["c0_orientation_svg"].endswith("c0_orientation.svg")
    finally:
        srv.shutdown()
        srv.server_close()
        app._PLATFORM = None


def test_v013_ui_contract(tmp_path: Path) -> None:
    out = tmp_path / "ui.html"
    build_ui(STANDALONE / "ui_src", out)
    html = out.read_text("utf-8-sig")
    js = (STANDALONE / "ui_src" / "app.js").read_text("utf-8")

    # 新增元素存在且不带 .primary
    m_btn = re.search(r'<button[^>]*id="lamp-recommend-btn"[^>]*>', html)
    assert m_btn and "primary" not in m_btn.group(0)

    for cid in ("lamp-rec", "evo-probe"):
        m_div = re.search(rf'<div[^>]*id="{cid}"[^>]*>', html)
        assert m_div, f"缺少 #{cid}"
        assert re.search(r"\bhidden\b", m_div.group(0)), f"#{cid} 默认必须 hidden"

    for route in ("/lamps/recommend", "/evo/inspect", "/furniture/match", "/real/setup_scene"):
        assert route in js, f"app.js 未接线 {route}"
    assert "runPhotometryEval('isolux')" in js


# ---- v0.13.0 壳侧边界单测：场景分流 / 家具装填 / 中止 / 参数校验 ----

def test_scene_routing_empty_evo_builds_from_stf() -> None:
    # 可读但无房间、无家具的 .evo 快检结果 -> 走 STF 建房分支（不跳过家具）
    routing = app._scene_routing_from_evo({"ok": True, "space_count": 0, "furniture_count": 0})
    assert routing["mode"] == "build_from_stf"
    assert routing["skip_furniture"] is False


def test_setup_scene_force_furniture_places_every_planned_item(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    app._PLATFORM = None

    ir_path = _make_ir(tmp_path / "ir.json")
    evo_furn = _make_evo(tmp_path / "has_furn.evo", space_count=1, furniture_count=5)

    place_calls: list[dict] = []

    def fake_registry(cmd: str, params: dict) -> dict:
        if cmd == "dialux.real.place_furniture":
            place_calls.append(params)
        return {"ok": True}

    monkeypatch.setattr(app, "_registry_call", fake_registry)
    monkeypatch.setattr(app, "_dialux_pids", lambda: [9999])

    # 有家具 .evo + force_furniture -> 不跳过，逐件装填计划件数
    res = app._setup_scene(None, evo=str(evo_furn), ir_path=str(ir_path), force_furniture=True)
    assert res["ok"] is True
    assert res["skipped_furniture"] is False
    assert res["furniture_planned"] == 3
    assert len(place_calls) == res["furniture_planned"]
    app._PLATFORM = None


def test_setup_scene_single_furniture_failure_continues(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    app._PLATFORM = None

    ir_path = _make_ir(tmp_path / "ir.json")
    evo_furn = _make_evo(tmp_path / "has_furn.evo", space_count=1, furniture_count=5)

    seen = {"n": 0}

    def fake_registry(cmd: str, params: dict) -> dict:
        if cmd == "dialux.real.place_furniture":
            seen["n"] += 1
            if seen["n"] == 1:
                raise RuntimeError("单件家具装填失败")
        return {"ok": True}

    monkeypatch.setattr(app, "_registry_call", fake_registry)
    monkeypatch.setattr(app, "_dialux_pids", lambda: [9999])

    # 单件失败 -> 其余继续，整体仍算成功并回报失败数
    res = app._setup_scene(None, evo=str(evo_furn), ir_path=str(ir_path), force_furniture=True)
    assert res["ok"] is True
    assert res["furniture_failed"] == 1
    assert res["furniture_placed"] == res["furniture_planned"] - 1
    assert res["errors"]
    app._PLATFORM = None


def test_setup_scene_all_furniture_failure_raises(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    app._PLATFORM = None

    ir_path = _make_ir(tmp_path / "ir.json")
    evo_furn = _make_evo(tmp_path / "has_furn.evo", space_count=1, furniture_count=5)

    def fake_registry(cmd: str, params: dict) -> dict:
        if cmd == "dialux.real.place_furniture":
            raise RuntimeError("装填失败")
        return {"ok": True}

    monkeypatch.setattr(app, "_registry_call", fake_registry)
    monkeypatch.setattr(app, "_dialux_pids", lambda: [9999])

    with pytest.raises(RuntimeError, match="家具装填全部失败"):
        app._setup_scene(None, evo=str(evo_furn), ir_path=str(ir_path), force_furniture=True)
    app._PLATFORM = None


def test_setup_scene_cancel_requested_aborts(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    app._PLATFORM = None

    run_id = "run-v013-cancel"
    ir_path = _make_ir(tmp_path / "ir.json")
    evo_furn = _make_evo(tmp_path / "has_furn.evo", space_count=1, furniture_count=5)

    monkeypatch.setattr(app, "_REAL_JOBS", {run_id: {"cancel_requested": True}})
    monkeypatch.setattr(app, "_registry_call", lambda cmd, params: {"ok": True})

    with pytest.raises(RuntimeError, match="用户中止"):
        app._setup_scene(run_id, evo=str(evo_furn), ir_path=str(ir_path), force_furniture=True)
    app._PLATFORM = None


def test_http_setup_scene_empty_body_returns_missing_param(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "TOKEN", "")
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    app._PLATFORM = None

    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        st, body = _post(f"http://127.0.0.1:{port}/api/real/setup_scene", {})
        assert st == 400
        assert body["code"] == "missing_param"
    finally:
        srv.shutdown()
        srv.server_close()
        app._PLATFORM = None
