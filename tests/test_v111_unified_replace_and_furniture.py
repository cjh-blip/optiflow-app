# -*- coding: utf-8 -*-
"""v1.11.0 回归门禁：已有 .evo 原地换型（不重导 STF、保留家具）+ 从零建房/换灯/摆家具一条龙。"""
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

ROOT = Path(__file__).resolve().parent.parent
STANDALONE = ROOT / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402
import core  # noqa: E402


def _make_evo(
    path: Path,
    *,
    space_count: int = 1,
    furniture_count: int = 0,
    lum_count: int = 12,
    proto_count: int = 1,
) -> Path:
    lines = ["ISO-10303-21;", "HEADER;", "ENDSEC;", "DATA;"]
    oid = 1
    for i in range(1, space_count + 1):
        lines.append(f"#{oid} = Space ({i}, 'Room-{i}', (#99));")
        oid += 1
    for i in range(1, proto_count + 1):
        lines.append(f"#{oid} = LuminairePrototype ({i}, 'p-{i}', (), #999, #998);")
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


def _make_ir(path: Path) -> Path:
    ir = {
        "schema_version": "0.1",
        "project": {"name": "v111_test", "units": "m"},
        "storeys": [{
            "level": 1,
            "spaces": [{
                "id": "R1",
                "name": "会议室",
                "ceil_h": 3.5,
                "polygon": [[0.0, 0.0], [8.0, 0.0], [8.0, 6.0], [0.0, 6.0]],
                "luminaires": [
                    {"id": "L1", "symbol": "CIRCLE-r8-1", "kind": "point", "x": 2.0, "y": 3.0, "z": 3.5},
                    {"id": "L2", "symbol": "CIRCLE-r8-2", "kind": "point", "x": 6.0, "y": 3.0, "z": 3.5},
                ],
                "furniture": [
                    {"id": "FURN_T1", "name": "会议桌1", "category": "table", "bbox": [1.5, 2.0, 3.5, 3.0]},
                    {"id": "FURN_T2", "name": "会议桌2", "category": "table", "bbox": [4.5, 2.0, 6.5, 3.0]},
                ],
            }],
        }],
    }
    path.write_text(json.dumps(ir, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _post(url: str, data: dict) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_replace_in_evo_never_imports_stf_and_preserves_furniture(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_dialux_pids", lambda: [])
    app._PLATFORM = None

    evo = _make_evo(tmp_path / "meeting_with_furn.evo", space_count=1, furniture_count=9, lum_count=12)
    ies = tmp_path / "downlight.ies"
    ies.write_text("IESNA:LM-63-2002\n", encoding="utf-8")
    sha = hashlib.sha256(ies.read_bytes()).hexdigest()

    calls: list[tuple[str, dict]] = []

    def fake_reg(cmd: str, params: dict) -> dict:
        calls.append((cmd, params))
        assert cmd != "dialux.real.import_stf", "已有 .evo 原地换型绝不允许重导 STF"
        return {"ok": True, "steps": [{"name": "ok", "ok": True}]}

    monkeypatch.setattr(app, "_registry_call", fake_reg)
    res = app._replace_in_evo(
        None,
        evo=str(evo),
        mappings=[{
            "source_prototype": "OldPanel-30W",
            "ies_path": str(ies),
            "ies_sha256": sha,
            "prototype_name": "LEDDownlightRc-23W",
        }],
    )
    assert res["ok"] is True
    assert res["mode"] == "replace_in_evo"
    assert res["imported_stf"] is False
    assert res["auto_launched"] is True
    assert res["furniture_before"] == 9
    assert res["furniture_after"] == 9
    assert res["furniture_preserved"] is True
    assert calls[0] == ("dialux.real.launch_dialux", {"evo": str(evo)})
    assert calls[1][0] == "dialux.real.replace_luminaires"
    assert calls[1][1]["source_prototype"] == "OldPanel-30W"
    assert calls[1][1]["scope"] == "all"


def test_http_replace_in_evo_validation_and_async_start(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "TOKEN", "")
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    app._PLATFORM = None

    evo = _make_evo(tmp_path / "room.evo", space_count=1, furniture_count=4, lum_count=8)
    ies = tmp_path / "lamp.ies"
    ies.write_text("IESNA:LM-63-2002\n", encoding="utf-8")

    import app_scene
    started: list[str] = []
    done = threading.Event()

    def _fake_job(run_id: str, body: dict) -> None:
        started.append(run_id)
        done.set()

    monkeypatch.setattr(app_scene, "_run_evo_replace_job", _fake_job)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        st_empty, b_empty = _post(f"http://127.0.0.1:{port}/api/real/replace_in_evo", {})
        assert st_empty == 400 and b_empty["code"] == "missing_param"

        st_nomap, b_nomap = _post(f"http://127.0.0.1:{port}/api/real/replace_in_evo", {"evo": str(evo)})
        assert st_nomap == 400 and b_nomap["code"] == "missing_param"

        st_ok, b_ok = _post(
            f"http://127.0.0.1:{port}/api/real/replace_in_evo",
            {"evo": str(evo), "mappings": [{"source_prototype": "OldType", "ies_path": str(ies)}]},
        )
        assert st_ok == 200 and b_ok["ok"] is True
        assert b_ok["status"] == "running"
        assert done.wait(timeout=3)
        assert started == [b_ok["run_id"]]
    finally:
        srv.shutdown()
        srv.server_close()
        app._REAL_ACTIVE = None
        app._PLATFORM = None


def test_replace_from_plan_blocks_stf_overwrite_on_evo_with_furniture(tmp_path: Path, monkeypatch) -> None:
    ies = tmp_path / "dl.ies"
    ies.write_text("IESNA:LM-63-2002\n", encoding="utf-8")
    plan = {"kind": "lamp_plan", "total_count": 2, "groups": [{"space": "R1", "symbol": "CIRCLE-r8", "kind": "point", "model": "M1", "count": 2, "ies_path": str(ies)}]}
    trace = {"lamps": [{"model": "M1"}, {"model": "M1"}], "models": ["M1"]}
    plan_p = tmp_path / "lamp_plan.json"
    trace_p = tmp_path / "stf_luminaires.json"
    plan_p.write_text(json.dumps(plan), encoding="utf-8")
    trace_p.write_text(json.dumps(trace), encoding="utf-8")
    evo_furn = _make_evo(tmp_path / "existing.evo", space_count=1, furniture_count=6, lum_count=12)

    monkeypatch.setattr(app, "_registry_call", lambda *a, **k: pytest.fail("已有家具 .evo 绝对禁止触发 STF 导入或真机动作"))
    with pytest.raises(ValueError, match="已有 6 件家具，禁止重导 STF"):
        app._replace_from_plan("rid", evo=str(evo_furn), plan_path=str(plan_p), trace_path=str(trace_p))


def test_replace_from_plan_assume_selected_never_imports_stf(tmp_path: Path, monkeypatch) -> None:
    ies = tmp_path / "dl.ies"
    ies.write_text("IESNA:LM-63-2002\n", encoding="utf-8")
    plan = {"kind": "lamp_plan", "total_count": 2, "groups": [{"space": "R1", "symbol": "CIRCLE-r8", "kind": "point", "model": "M1", "count": 2, "ies_path": str(ies)}]}
    trace = {"lamps": [{"model": "M1"}, {"model": "M1"}], "models": ["M1"]}
    plan_p = tmp_path / "lamp_plan.json"
    trace_p = tmp_path / "stf_luminaires.json"
    plan_p.write_text(json.dumps(plan), encoding="utf-8")
    trace_p.write_text(json.dumps(trace), encoding="utf-8")

    cmds: list[str] = []
    monkeypatch.setattr(app, "_registry_call", lambda cmd, p: cmds.append(cmd) or {"ok": True, "steps": []})
    res = app._replace_from_plan("rid", evo=None, ensure_import=True, plan_path=str(plan_p), trace_path=str(trace_p), assume_selected=True)
    assert res["imported_stf"] is False
    assert cmds == ["dialux.real.replace_luminaires"]


def test_replace_from_plan_from_scratch_with_include_furniture_order(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_dialux_pids", lambda: [])
    app._PLATFORM = None

    ir_p = _make_ir(tmp_path / "ir.json")
    ies = tmp_path / "dl.ies"
    ies.write_text("IESNA:LM-63-2002\n", encoding="utf-8")
    plan = {"kind": "lamp_plan", "total_count": 2, "ir": str(ir_p), "groups": [{"space": "R1", "symbol": "CIRCLE-r8", "kind": "point", "model": "M1", "count": 2, "ies_path": str(ies)}]}
    trace = {"lamps": [{"model": "M1"}, {"model": "M1"}], "models": ["M1"]}
    plan_p = tmp_path / "lamp_plan.json"
    trace_p = tmp_path / "stf_luminaires.json"
    stf_p = tmp_path / "room.stf"
    plan_p.write_text(json.dumps(plan), encoding="utf-8")
    trace_p.write_text(json.dumps(trace), encoding="utf-8")
    stf_p.write_text("[VERSION]\n", encoding="utf-8")
    monkeypatch.setattr(app, "_run_artifact_file", lambda rid, name: tmp_path / name)
    monkeypatch.setattr(app, "_run_artifact_dir", lambda rid: tmp_path)

    seq: list[tuple[str, dict]] = []

    def fake_reg(cmd: str, params: dict) -> dict:
        seq.append((cmd, params))
        if cmd == "dialux.real.import_stf":
            _make_evo(tmp_path / "room.evo", space_count=1, furniture_count=0, lum_count=2, proto_count=1)
        elif cmd == "dialux.real.place_furniture" and params.get("save") is True:
            _make_evo(tmp_path / "room.evo", space_count=1, furniture_count=2, lum_count=2, proto_count=1)
        return {"ok": True, "steps": [{"name": "ok", "ok": True}]}

    monkeypatch.setattr(app, "_registry_call", fake_reg)
    res = app._replace_from_plan(
        "rid",
        evo=None,
        ensure_import=True,
        plan_path=str(plan_p),
        trace_path=str(trace_p),
        stf_path=str(stf_p),
        include_furniture=True,
        ir_path=str(ir_p),
    )
    assert [c[0] for c in seq] == [
        "dialux.real.launch_dialux",
        "dialux.real.import_stf",
        "dialux.real.replace_luminaires",
        "dialux.real.place_furniture",
        "dialux.real.place_furniture",
    ]
    assert seq[0][1] == {"evo": ""}
    assert seq[3][1]["save"] is False
    assert seq[4][1]["save"] is True
    assert res["furniture_planned"] == 2
    assert res["furniture_placed"] == 2
    assert res["evo_furniture_count"] == 2
    assert res["evo"] == str(tmp_path / "room.evo")


def test_setup_scene_auto_launches_dialux_when_not_running(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_dialux_pids", lambda: [])
    app._PLATFORM = None

    ir_p = _make_ir(tmp_path / "ir.json")
    monkeypatch.setattr(
        core,
        "make_inputs",
        lambda ir_arg, out_dir: {
            "ok": True,
            "stf": str((Path(out_dir) / "room.stf").write_text("[VERSION]\n", encoding="utf-8") and (Path(out_dir) / "room.stf")),
        },
    )
    seq: list[tuple[str, dict]] = []

    def fake_reg(cmd: str, params: dict) -> dict:
        seq.append((cmd, params))
        if cmd == "dialux.real.import_stf":
            _make_evo(Path(params["stf"]).with_name("room.evo"), space_count=1, furniture_count=2, lum_count=2)
        return {"ok": True}

    monkeypatch.setattr(app, "_registry_call", fake_reg)
    res = app._setup_scene("rid-launch", evo=None, ir_path=str(ir_p))
    assert seq[0] == ("dialux.real.launch_dialux", {"evo": ""})
    assert seq[1][0] == "dialux.real.import_stf"
    assert res["auto_launched"] is True
    assert res["furniture_placed"] == 2


def test_v111_ui_contract() -> None:
    html = (STANDALONE / "ui.html").read_text(encoding="utf-8-sig")
    assert "/real/replace_in_evo" in html
    assert "btn-evo-replace-inplace" in html
    assert "chk-include-furniture" in html
