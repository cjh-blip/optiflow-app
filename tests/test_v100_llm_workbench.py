# -*- coding: utf-8 -*-
"""v1.0.0 Phase 7 验收测试：AI 配置、用途识别、受控改参 diff、国标 RAG、深度选灯与多项目工作区。"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from threading import Thread

import pytest

ROOT = Path(__file__).resolve().parents[1]
STANDALONE = ROOT / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))


def _make_meeting_ir() -> dict:
    return {
        "storeys": [
            {
                "name": "F1",
                "spaces": [
                    {
                        "id": "room-video",
                        "name": "大会议室",
                        "ceil_h": 3.5,
                        "polygon": [[0.0, 0.0], [10.0, 0.0], [10.0, 7.0], [0.0, 7.0]],
                        "area_m2": 70.0,
                        "luminaires": [
                            {"symbol": "CIRCLE-r7.6-1", "kind": "point", "x": 2.5, "y": 2.0, "z": 3.5},
                            {"symbol": "CIRCLE-r7.6-2", "kind": "point", "x": 7.5, "y": 2.0, "z": 3.5},
                            {"symbol": "CIRCLE-r7.6-3", "kind": "point", "x": 2.5, "y": 5.0, "z": 3.5},
                            {"symbol": "CIRCLE-r7.6-4", "kind": "point", "x": 7.5, "y": 5.0, "z": 3.5},
                        ],
                    },
                    {
                        "id": "furn-round",
                        "name": "家具_圆桌_01",
                        "polygon": [[4.0, 3.0], [4.7, 3.3], [5.0, 4.0], [4.7, 4.7], [4.0, 5.0], [3.3, 4.7], [3.0, 4.0], [3.3, 3.3]],
                    },
                ],
            }
        ]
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


def test_ai_config_purpose_intent_gb_search_and_deep_optimize(srv, tmp_path: Path) -> None:
    s, base, app = srv
    port = s.server_address[1]

    # 1) Default AI config is offline deterministic without secrets
    c, cfg = _req(port, "/api/ai/config")
    assert c == 200 and cfg["ok"] is True and cfg["mode"] == "offline_deterministic"

    # Save masked key & keep stored strictly under tmp BASE
    c, saved = _req(port, "/api/ai/config", {
        "action": "save",
        "base_url": "http://127.0.0.1:3425/v1",
        "model": "group/deepseek",
        "api_key": "sk-test-secret",
        "enabled": False,
    })
    assert c == 200 and saved["has_api_key"] is True and "api_key" not in saved
    assert (base / "ai_config.json").is_file()

    # 2) Seed run IR
    rid = app._ensure_run({}, kind="v100_test")
    art = app._run_artifact_dir(rid)
    (art / "ir.json").write_text(json.dumps(_make_meeting_ir()), encoding="utf-8")

    # 3) Purpose inference offline -> returns confirmation candidate without auto-applying
    c, purp = _req(port, "/api/ai/infer_purpose", {"run_id": rid, "user_hint": "视频会议室"})
    assert c == 200 and purp["ok"] is True and purp["applied"] is False and purp["requires_confirmation"] is True
    assert purp["room_candidate"]["room_type"] == "视频会议室"
    assert purp["room_candidate"]["target_lux"] == 750.0
    assert len(purp["furniture_candidates"]) == 1

    # 4) Controlled intent diff -> dry run, never mutates disk
    c, intent = _req(port, "/api/ai/intent", {"text": "把目标照度改成 750 lx，筛选 4000K、35W 以下面板灯"})
    assert c == 200 and intent["dry_run"] is True and intent["applied"] is False
    assert any(a["action"] == "set_target_lux" for a in intent["actions"])
    assert any(d["after"] == 750.0 for d in intent["diff"])

    # 5) GB/T 50034-2024 RAG retrieval with verified pages
    c, gb = _req(port, "/api/ai/gb_search", {"query": "视频会议室"})
    assert c == 200 and gb["ok"] is True and gb["count"] >= 1
    assert gb["hits"][0]["pdf_page"] == "34"
    assert gb["hits"][0]["criteria_values"]["illuminance_avg"] == 750.0

    # 6) AI deep optimize offline fallback -> returns structured diff without writing lamp_plan.json
    c, dopt = _req(port, "/api/ai/deep_optimize", {"run_id": rid, "target_lx": 500.0})
    assert c == 200 and dopt["ok"] is True and dopt["applied"] is False and dopt["requires_confirmation"] is True
    assert dopt["mode"] == "offline_fallback"
    assert dopt["recommended_plan"] and len(dopt["diff"]) >= 3
    assert not (art / "lamp_plan.json").exists()


def test_workspace_projects_archive_and_ui_workbench_elements(srv) -> None:
    s, _, app = srv
    port = s.server_address[1]
    rid = app._ensure_run({}, kind="ws")

    c, ws1 = _req(port, "/api/workspace/projects")
    assert c == 200 and ws1["active_count"] >= 1
    assert any(p["run_id"] == rid and p["archived"] is False for p in ws1["projects"])

    c, arch = _req(port, "/api/workspace/archive", {"run_id": rid, "archived": True, "title": "208会议室项目"})
    assert c == 200 and arch["archived"] is True and arch["archived_count"] >= 1
    assert any(p["run_id"] == rid and p["title"] == "208会议室项目" and p["archived"] is True for p in arch["projects"])

    ui = (STANDALONE / "ui.html").read_text(encoding="utf-8-sig")
    for eid in ("btn-workspace", "wb-drawer", "btn-ai-open", "ai-drawer", "lamp-ai-opt-btn", "ai-intent-input", "ai-gb-input"):
        assert f'id="{eid}"' in ui
    for step_lbl in ("01 图纸与空间", "02 选灯与调光", "03 生成与交接", "04 真机复算", "05 验收与交付"):
        assert step_lbl in ui


def test_drawers_resizable_and_wide_toggle() -> None:
    browser_candidates = (
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    )
    browsers = [p for p in browser_candidates if p.exists()]
    if not browsers:
        pytest.skip("headless Chromium unavailable")

    ui_src = (STANDALONE / "ui.html").read_text(encoding="utf-8-sig")
    probe_js = """
<script>
window.addEventListener('DOMContentLoaded', () => {
  setTimeout(() => {
    const ids = ['ai-drawer', 'meta-drawer', 'wb-drawer', 'gs-settings-drawer'];
    const hasResizer = {};
    ids.forEach((id) => {
      hasResizer[id] = Boolean(document.querySelector(`#${id} > .drawer-resizer`));
    });
    const d = document.getElementById('ai-drawer');
    const wide = document.getElementById('ai-wide');
    const handle = d?.querySelector(':scope > .drawer-resizer');
    d.hidden = false;
    const defaultW = Math.round(d.getBoundingClientRect().width);
    const defaultSW = document.documentElement.scrollWidth;
    const defaultVW = document.documentElement.clientWidth;

    wide.click();
    const wideW = Math.round(d.getBoundingClientRect().width);
    const wideSaved = JSON.parse(localStorage.getItem('gs.drawer.widths.v1') || '{}')['ai-drawer'];
    const wideBtnText = wide.textContent;
    const wideSW = document.documentElement.scrollWidth;

    wide.click();
    const restoredW = Math.round(d.getBoundingClientRect().width);
    const restoredSaved = JSON.parse(localStorage.getItem('gs.drawer.widths.v1') || '{}')['ai-drawer'] ?? null;

    handle.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    handle.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', shiftKey: true, bubbles: true }));
    const keyW = Math.round(d.getBoundingClientRect().width);

    handle.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', shiftKey: true, bubbles: true }));
    handle.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', shiftKey: true, bubbles: true }));
    handle.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', shiftKey: true, bubbles: true }));
    const clampedMinW = Math.round(d.getBoundingClientRect().width);

    handle.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    const dblResetW = Math.round(d.getBoundingClientRect().width);

    // Simulate pointer drag leftward (wider) on right-hand drawer handle
    handle.dispatchEvent(new PointerEvent('pointerdown', { button: 0, clientX: 860, pointerId: 1, bubbles: true }));
    handle.dispatchEvent(new PointerEvent('pointermove', { clientX: 660, pointerId: 1, bubbles: true }));
    handle.dispatchEvent(new PointerEvent('pointerup', { clientX: 660, pointerId: 1, bubbles: true }));
    const dragW = Math.round(d.getBoundingClientRect().width);
    const dragSW = document.documentElement.scrollWidth;

    // Clamp max at 92vw
    handle.dispatchEvent(new PointerEvent('pointerdown', { button: 0, clientX: 660, pointerId: 2, bubbles: true }));
    handle.dispatchEvent(new PointerEvent('pointermove', { clientX: -2000, pointerId: 2, bubbles: true }));
    handle.dispatchEvent(new PointerEvent('pointerup', { clientX: -2000, pointerId: 2, bubbles: true }));
    const clampedMaxW = Math.round(d.getBoundingClientRect().width);
    const maxAllowed = Math.floor(window.innerWidth * 0.92);

    const out = {
      hasResizer,
      defaultW, defaultSW, defaultVW,
      wideW, wideSaved, wideBtnText, wideSW,
      restoredW, restoredSaved,
      keyW, clampedMinW, dblResetW,
      dragW, dragSW, clampedMaxW, maxAllowed,
    };
    const pre = document.createElement('pre');
    pre.textContent = 'GSDRW' + JSON.stringify(out) + 'ENDGSDRW';
    document.body.appendChild(pre);
  }, 150);
});
</script></body>
"""
    with tempfile.TemporaryDirectory() as td:
        probed = Path(td) / "drawer_probe.html"
        probed.write_text(ui_src.replace("</body>", probe_js), encoding="utf-8")
        r = None
        for browser in browsers:
            cand = subprocess.run(
                [
                    str(browser),
                    "--headless=new",
                    "--disable-gpu",
                    "--no-sandbox",
                    "--window-size=1280,800",
                    "--virtual-time-budget=2500",
                    "--dump-dom",
                    probed.as_uri(),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if cand.returncode == 0 and cand.stdout.strip():
                r = cand
                break
        if r is None:
            pytest.skip("headless Chromium unavailable")
        m = re.search(r"GSDRW(\{.*?\})ENDGSDRW", r.stdout)
        assert m, "no GSDRW probe payload"
        data = json.loads(m.group(1))

    assert all(data["hasResizer"].values()), data["hasResizer"]
    assert 410 <= data["defaultW"] <= 430, data
    assert data["wideW"] >= 680, data
    assert data["wideSaved"] == data["wideW"], data
    assert data["wideBtnText"] == "还原", data
    assert data["restoredW"] == data["defaultW"], data
    assert data["restoredSaved"] is None, data
    assert data["keyW"] == data["defaultW"] + 140, data
    assert data["clampedMinW"] == 320, data
    assert data["dblResetW"] == data["defaultW"], data
    assert data["dragW"] == data["defaultW"] + 200, data
    assert data["clampedMaxW"] == data["maxAllowed"], data
    assert data["defaultSW"] <= data["defaultVW"], data
    assert data["wideSW"] <= data["defaultVW"], data
    assert data["dragSW"] <= data["defaultVW"], data
