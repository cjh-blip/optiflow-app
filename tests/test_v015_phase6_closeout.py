# -*- coding: utf-8 -*-
"""v0.15.0 Phase 6 收口测试：单灯微调、UGR 棒棒糖图接口、多方案对比与路由模块约束。"""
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


def _make_sample_ir() -> dict:
    return {
        "storeys": [
            {
                "name": "F1",
                "spaces": [
                    {
                        "id": "room-1",
                        "name": "会议室",
                        "ceil_h": 3.2,
                        "polygon": [[0.0, 0.0], [8.0, 0.0], [8.0, 6.0], [0.0, 6.0]],
                        "area_m2": 48.0,
                        "luminaires": [
                            {"symbol": "CIRCLE-r7.6-1", "kind": "point", "x": 2.0, "y": 1.5, "z": 3.2, "flux": 3600.0, "power_w": 30.0},
                            {"symbol": "CIRCLE-r7.6-2", "kind": "point", "x": 6.0, "y": 1.5, "z": 3.2, "flux": 3600.0, "power_w": 30.0},
                            {"symbol": "CIRCLE-r7.6-3", "kind": "point", "x": 2.0, "y": 4.5, "z": 3.2, "flux": 3600.0, "power_w": 30.0},
                            {"symbol": "CIRCLE-r7.6-4", "kind": "point", "x": 6.0, "y": 4.5, "z": 3.2, "flux": 3600.0, "power_w": 30.0},
                        ],
                    }
                ],
            }
        ]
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


def _req(port: int, path: str, body: dict | None = None) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    if body is None:
        r = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
    else:
        r = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
    try:
        with opener.open(r, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_lamp_tune_overrides_persist_and_affect_photometry(srv, tmp_path: Path) -> None:
    s, _, app = srv
    port = s.server_address[1]
    rid = app._ensure_run({}, kind="lamp_tune")
    art = app._run_artifact_dir(rid)
    ir_path = art / "ir.json"
    ir_path.write_text(json.dumps(_make_sample_ir()), encoding="utf-8")

    # 1) baseline eval
    code, base_ev = _req(port, "/api/photometry/evaluate", {"run_id": rid})
    assert code == 200 and base_ev["ok"] is True

    # 2) list luminaires
    code, lst = _req(port, "/api/lamps/tune", {"run_id": rid, "action": "list"})
    assert code == 200 and lst["ok"] is True
    assert len(lst["luminaires"]) == 4
    assert lst["overrides_count"] == 0

    # 3) save single-lamp overrides (halve dimming on all 4 lamps + rotate C0 + tweak z)
    ovs = [{"index": i, "dimming": 0.5, "c0_deg": 45.0, "tilt_deg": 10.0} for i in range(4)]
    code, sv = _req(port, "/api/lamps/tune", {"run_id": rid, "action": "save", "overrides": ovs})
    assert code == 200 and sv["ok"] is True
    assert sv["overrides_count"] == 4
    lp_disk = json.loads((art / "lamp_plan.json").read_text(encoding="utf-8"))
    assert len(lp_disk["luminaire_overrides"]) == 4

    # 4) re-evaluate photometry: dimming=0.5 should cut predicted_avg_lx in half
    code, tuned_ev = _req(port, "/api/photometry/evaluate", {"run_id": rid})
    assert code == 200 and tuned_ev["ok"] is True
    assert tuned_ev["predicted_avg_lx"] == pytest.approx(base_ev["predicted_avg_lx"] * 0.5, rel=0.05)

    # 5) invalid dimming rejected
    code, bad = _req(port, "/api/lamps/tune", {"run_id": rid, "action": "save", "overrides": [{"index": 0, "dimming": 1.8}]})
    assert code == 400 and bad["ok"] is False

    # 6) reset clears overrides
    code, rst = _req(port, "/api/lamps/tune", {"run_id": rid, "action": "reset"})
    assert code == 200 and rst["overrides_count"] == 0


def test_ugr_svg_honest_empty_and_measured(srv) -> None:
    s, _, app = srv
    port = s.server_address[1]
    rid = app._ensure_run({}, kind="ugr")

    # No measured UGR points -> honest empty state SVG
    code, empty_res = _req(port, "/api/photometry/ugr_svg", {"run_id": rid})
    assert code == 200 and empty_res["ok"] is True
    assert empty_res["measured_count"] == 0
    assert "未布测 UGR" in empty_res["svg"]

    # Explicit measured seat points -> lollipop chart SVG with limit line
    code, meas_res = _req(
        port,
        "/api/photometry/ugr_svg",
        {"run_id": rid, "limit": 19.0, "ugr_items": [{"label": "席位A", "ugr": 16.2}, {"label": "席位B", "ugr": 18.4}]},
    )
    assert code == 200 and meas_res["ok"] is True
    assert meas_res["measured_count"] == 2
    assert "16.2" in meas_res["svg"]
    assert "国标限值 19" in meas_res["svg"]


def test_compare_cross_track_warning_and_ui_ids() -> None:
    ui = (STANDALONE / "ui.html").read_text(encoding="utf-8-sig")
    for elem_id in ("btn-lamp-tune", "lamp-tune-modal", "lamp-tune-save", "view-ugr", "toggle-compare", "panel-compare", "btn-save-variant"):
        assert f'id="{elem_id}"' in ui

    import app
    code, res = app._compare_variants_http({
        "variants": [
            {"label": "预估", "source_track": "predicted", "avg_lx": 500.0, "u0": 0.65, "installed_lpd_w_m2": 6.0, "installed_power_w": 300.0},
            {"label": "实测", "source_track": "measured", "avg_lx": 540.0, "u0": 0.68, "ugr_max": 16.2, "installed_lpd_w_m2": 6.0, "installed_power_w": 300.0},
        ]
    })
    assert code == 200 and res["cross_track"] is True
    assert res["warning"]
