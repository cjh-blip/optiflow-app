# -*- coding: utf-8 -*-
"""v1.8.0 验收测试：壳侧 /api/lamps/tune 倾角持久化与 /api/meta/strategy 跨角色倾角联合优化。"""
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
        with opener.open(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def _seed_ir(app) -> tuple[str, Path]:
    rid = app._ensure_run({}, kind="v180_test")
    art = app._run_artifact_dir(rid)
    ir_p = art / "ir.json"
    ir_p.write_text(
        json.dumps(
            {
                "schema_version": "0.1",
                "storeys": [
                    {
                        "level": 1,
                        "spaces": [
                            {
                                "id": "R1",
                                "name": "视频会议室",
                                "ceil_h": 3.0,
                                "polygon": [[0.0, 0.0], [10.0, 0.0], [10.0, 6.0], [0.0, 6.0]],
                                "luminaires": [
                                    {"x": 2.5, "y": 3.0, "z": 3.0, "c0_deg": 0.0, "role": "main", "flux": 4000.0, "power_w": 36.0},
                                    {"x": 5.0, "y": 3.0, "z": 3.0, "c0_deg": 0.0, "role": "task_fill", "flux": 3500.0, "power_w": 30.0},
                                    {"x": 7.5, "y": 3.0, "z": 3.0, "c0_deg": 0.0, "role": "main", "flux": 4000.0, "power_w": 36.0},
                                    {"x": 5.0, "y": 0.7, "z": 3.0, "c0_deg": 270.0, "role": "wall_wash", "flux": 2600.0, "power_w": 22.0},
                                ],
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return rid, art


def test_lamps_tune_tilt_deg_persists_and_changes_photometry(srv) -> None:
    s, _, app = srv
    port = s.server_address[1]
    rid, art = _seed_ir(app)

    # 1) 基线 tilt=0 评估
    c, eval0 = _req(port, "/api/photometry/evaluate", {"run_id": rid, "target_lx": 300.0})
    assert c == 200 and eval0["ok"] is True

    # 2) 通过 /api/lamps/tune 保存 tilt_deg=25.0 与 role
    c, save_res = _req(
        port,
        "/api/lamps/tune",
        {
            "action": "save",
            "run_id": rid,
            "overrides": [
                {"index": 0, "tilt_deg": 25.0, "role": "wall_wash"},
                {"index": 2, "tilt_deg": 25.0, "c0_deg": 180.0},
            ],
        },
    )
    assert c == 200 and save_res["overrides_count"] == 2
    lp_saved = json.loads((art / "lamp_plan.json").read_text(encoding="utf-8"))
    assert lp_saved["luminaire_overrides"]["0"]["tilt_deg"] == 25.0
    assert lp_saved["luminaire_overrides"]["0"]["role"] == "wall_wash"

    # 3) action=list 回读校验
    c, list_res = _req(port, "/api/lamps/tune", {"action": "list", "run_id": rid})
    assert c == 200 and list_res["luminaires"][0]["tilt_deg"] == 25.0

    # 4) 倾角变化后光度评估结果产生真实差异
    c, eval25 = _req(port, "/api/photometry/evaluate", {"run_id": rid, "target_lx": 300.0})
    assert c == 200 and eval25["ok"] is True
    assert (
        eval25["predicted_avg_lx"] != eval0["predicted_avg_lx"]
        or eval25["predicted_u0"] != eval0["predicted_u0"]
    )


def test_meta_strategy_endpoint_joint_tilt_dali(srv) -> None:
    s, _, app = srv
    port = s.server_address[1]
    rid, _ = _seed_ir(app)

    c, res = _req(
        port,
        "/api/meta/strategy",
        {
            "run_id": rid,
            "strategy_id": "general_office",
            "target_lx": 200.0,
            "target_u0": 0.55,
            "lpd_limit": 6.0,
            "enable_tilt_opt": True,
        },
    )
    assert c == 200 and res["ok"] is True
    assert res["requires_confirmation"] is True and res["applied"] is False
    jt = [cand for cand in res["tier1_pareto"] if cand["id"] == "joint_tilt_dali"]
    assert len(jt) == 1
    assert "tilt_degs" in jt[0] and len(jt[0]["tilt_degs"]) == 4
    assert "predicted_wall_avg_lx" in jt[0]
