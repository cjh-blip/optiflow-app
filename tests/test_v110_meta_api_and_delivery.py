# -*- coding: utf-8 -*-
"""v1.1.0 验收测试：/api/meta/{assumptions,what_if,explain}、防篡改校核及 delivery 报告内嵌。"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from threading import Thread

import pytest

ROOT = Path(__file__).resolve().parents[1]
STANDALONE = ROOT / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))


def _make_room_ir() -> dict:
    return {
        "schema_version": "0.1",
        "storeys": [
            {
                "level": 1,
                "spaces": [
                    {
                        "id": "R1",
                        "name": "小会议室",
                        "ceil_h": 3.0,
                        "polygon": [[0.0, 0.0], [8.0, 0.0], [8.0, 6.0], [0.0, 6.0]],
                        "area_m2": 48.0,
                        "luminaires": [
                            {"id": f"L{i+1}", "symbol": "PANEL-1", "kind": "point", "x": x, "y": y, "z": 3.0}
                            for i, (x, y) in enumerate([(2.0, 1.5), (6.0, 1.5), (2.0, 4.5), (6.0, 4.5)])
                        ],
                    }
                ],
            }
        ],
    }


@pytest.fixture()
def srv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    monkeypatch.delenv("GUANGSHU_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("GUANGSHU_LLM_API_KEY", raising=False)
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


def test_meta_assumptions_what_if_explain_and_delivery(srv, tmp_path: Path) -> None:
    s, base, app = srv
    port = s.server_address[1]
    import app_meta
    import delivery

    rid = app._ensure_run({}, kind="v110_test")
    art = app._run_artifact_dir(rid)
    (art / "ir.json").write_text(json.dumps(_make_room_ir()), encoding="utf-8")

    # 1) GET / POST /api/meta/assumptions
    c, a0 = _req(port, f"/api/meta/assumptions?run_id={rid}")
    assert c == 200 and a0["ok"] is True
    assert "items" in a0 and len(a0["items"]) >= 7
    assert (art / "assumptions.json").is_file()

    c, a1 = _req(
        port,
        "/api/meta/assumptions",
        {
            "run_id": rid,
            "overrides": {
                "maintenance_factor": 0.75,
                "luminaire_ies_binding": {"confirmed": True},
            },
        },
    )
    assert c == 200 and a1["ok"] is True
    by_k = {it["key"]: it for it in a1["items"]}
    assert by_k["maintenance_factor"]["status"] == "known_from_source"
    assert by_k["maintenance_factor"]["value"] == 0.75

    # 2) POST /api/meta/what_if (< 150 ms)
    c, wf = _req(
        port,
        "/api/meta/what_if",
        {
            "run_id": rid,
            "target_lx": 300.0,
            "target_u0": 0.60,
            "lpd_limit": 8.0,
            "candidates": [
                {"id": "PlanA", "label": "Plan A", "predicted_avg_lx": 360.0, "predicted_u0": 0.72, "predicted_lpd_w_m2": 6.0},
                {"id": "PlanB", "label": "Plan B", "predicted_avg_lx": 510.0, "predicted_u0": 0.74, "predicted_lpd_w_m2": 9.4},
            ],
            "selected_id": "PlanA",
        },
    )
    assert c == 200 and wf["ok"] is True
    assert wf["elapsed_ms"] < 150.0
    assert (art / "sensitivity_report.json").is_file()
    assert len(wf["rejection_ledger"]["rejected"]) == 1

    # 3) GET /api/meta/explain 离线确定性 + 反向验证防篡改闸
    c, ex_off = _req(port, f"/api/meta/explain?run_id={rid}")
    assert c == 200 and ex_off["ok"] is True and ex_off["mode"] == "deterministic"
    assert ex_off["guard"]["passed"] is True

    # 反向验证：注入错误照度 999.9 lx -> 必须拦截并回退
    code_bad, ex_bad = app_meta.meta_explain_get(
        {"run_id": rid},
        llm_callable=lambda _t: "该方案预估平均照度达到 999.9 lx，远超标准。",
    )
    assert code_bad == 200 and ex_bad["mode"] == "llm_rejected_fallback"
    assert ex_bad["guard"]["passed"] is False
    assert "999.9" not in ex_bad["text"]

    # 还原真实照度 -> 通过
    true_avg = wf["baseline"]["predicted_avg_lx"]
    code_ok, ex_ok = app_meta.meta_explain_get(
        {"run_id": rid},
        llm_callable=lambda _t: f"方案预估平均照度 {true_avg} lx（标定状态 {wf['calibration_status']}）。",
    )
    assert code_ok == 200 and ex_ok["mode"] == "llm_verified"
    assert ex_ok["guard"]["passed"] is True

    # 4) delivery.py 内嵌假设声明与 What-If 表
    html_out = delivery.render_standalone_report_html(
        run_id=rid,
        manifest={"run_id": rid, "stage": "inputs_ready", "artifacts": [{"path": str(art / "ir.json")}]},
        report_values=None,
        overlay_svg=None,
        lamps=None,
        assets=[],
    )
    assert "输入假设审计声明（M1）" in html_out
    assert "What-If 敏感性扫描（M4" in html_out
    assert "Plan B" in html_out

    zip_out = tmp_path / "deliver_v110.zip"
    dres = delivery.make_delivery(str(art), str(zip_out), project="TestV110", date="20261214")
    assert dres["ok"] is True
    assert "输入假设声明（M1）" in dres["summary_md"]
    assert "What-If 敏感性扫描（M4" in dres["summary_md"]
    with zipfile.ZipFile(zip_out, "r") as zf:
        assert any(n.endswith("交接摘要.md") for n in zf.namelist())
