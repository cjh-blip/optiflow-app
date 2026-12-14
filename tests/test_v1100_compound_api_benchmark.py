# -*- coding: utf-8 -*-
"""v1.10.0 验收测试：壳侧真实 HTTP 串联 /api/meta/diagnose -> /api/meta/self_correct 复合故障压缩基准。"""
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


def _req(port: int, path: str, body: dict) -> tuple[int, dict]:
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


def test_http_diagnose_to_self_correct_compound_benchmark(srv, tmp_path: Path) -> None:
    s, _, app = srv
    port = s.server_address[1]
    rid = app._ensure_run({}, kind="v1100_bench")
    art = app._run_artifact_dir(rid)

    ies_path = tmp_path / "asym_bench.ies"
    ies_path.write_text(
        "\n".join(
            [
                "IESNA:LM-63-2002",
                "[MANUFAC] Bench",
                "[LUMCAT] ASYM-BENCH",
                "TILT=NONE",
                "1 8200 1.0 8 2 1 2 0.25 1.2 0.05",
                "1 1 75.0",
                "0 15 30 45 60 75 85 90",
                "0 90",
                "2200 2600 3200 2500 1050 140 10 0",
                "2200 1600 750 220 30 5 0 0",
            ]
        ),
        encoding="utf-8",
    )

    ir_bytes = json.dumps(
        {
            "schema_version": "0.1",
            "storeys": [
                {
                    "level": 1,
                    "spaces": [
                        {
                            "id": "R-BENCH",
                            "name": "复合故障基准会议室",
                            "ceil_h": 2.65,
                            "polygon": [[0.0, 0.0], [10.0, 0.0], [10.0, 6.0], [0.0, 6.0]],
                            "luminaires": [
                                {"x": x, "y": y, "z": 2.65, "c0_deg": 90.0, "ies_path": str(ies_path), "power_w": 75.0}
                                for x in (1.7, 5.0, 8.3)
                                for y in (1.3, 3.0, 4.7)
                            ],
                        }
                    ],
                }
            ],
        },
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")
    lp_bytes = json.dumps({"kind": "lamp_plan", "groups": []}, ensure_ascii=False, indent=2).encode("utf-8")
    (art / "ir.json").write_bytes(ir_bytes)
    (art / "lamp_plan.json").write_bytes(lp_bytes)

    c1, diag = _req(
        port,
        "/api/meta/diagnose",
        {"run_id": rid, "target_lx": 300.0, "target_u0": 0.52, "lpd_limit": 8.0, "spacing": 0.60},
    )
    assert c1 == 200 and diag["ok"] is True
    assert "over_illuminated_lpd_fail" in diag["fault_codes"]
    assert "low_uniformity_orientation" in diag["fault_codes"]
    assert "low_uniformity_sh_ratio" in diag["fault_codes"]

    c2, corr = _req(
        port,
        "/api/meta/self_correct",
        {"run_id": rid, "strategy_id": "general_office", "target_lx": 300.0, "target_u0": 0.52, "lpd_limit": 8.0, "spacing": 0.60},
    )
    assert c2 == 200 and corr["ok"] is True
    assert corr["status"] == "converged_l1"
    assert corr["rounds_executed"] <= 3
    assert corr["elapsed_ms"] < 500.0
    assert corr["applied"] is False and corr["requires_confirmation"] is True
    assert corr["final_diagnosis"]["compliant_predicted"] is True
    assert (art / "diagnosis_trace.json").is_file()
    # 未经人工确认，磁盘 ir.json 与 lamp_plan.json 逐字节不准被修改
    assert (art / "ir.json").read_bytes() == ir_bytes
    assert (art / "lamp_plan.json").read_bytes() == lp_bytes
