# -*- coding: utf-8 -*-
"""v1.6.0 验收测试：三大黄金决策门 API、Gate 3 实测门禁、旧 run_id 兼容、三档视口亮/暗双主题无遮挡无溢出。"""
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

EDGE_CANDIDATES = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)


def _find_edge() -> Path | None:
    for p in EDGE_CANDIDATES:
        if p.exists():
            return p
    return None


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


def test_gates_api_guardrail_and_legacy_run_compat(srv) -> None:
    s, base, app = srv
    port = s.server_address[1]

    # 模拟 v1.0.0 旧 run_id：仅有 ir.json，无任何新 artifacts/*.json
    rid = app._ensure_run({}, kind="legacy_v100")
    art = app._run_artifact_dir(rid)
    (art / "ir.json").write_text(
        json.dumps(
            {
                "schema_version": "0.1",
                "storeys": [
                    {
                        "level": 1,
                        "spaces": [
                            {
                                "id": "R1",
                                "name": "旧版会议室",
                                "ceil_h": 3.0,
                                "polygon": [[0.0, 0.0], [8.0, 0.0], [8.0, 6.0], [0.0, 6.0]],
                                "luminaires": [{"x": 2.0, "y": 3.0, "z": 3.0}, {"x": 6.0, "y": 3.0, "z": 3.0}],
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    # 1) 旧 run_id 兼容读通 /api/meta/gates 与 /api/meta/explain
    c, g0 = _req(port, f"/api/meta/gates?run_id={rid}")
    assert c == 200 and g0["ok"] is True and g0["has_dialux_measured"] is False
    c, ex0 = _req(port, f"/api/meta/explain?run_id={rid}")
    assert c == 200 and ex0["ok"] is True

    # 2) Gate 1 & Gate 2 决策持久化
    c, g1 = _req(port, "/api/meta/gate_decide", {"run_id": rid, "gate": "gate1", "decision": "confirmed", "note": "选均衡策略"})
    assert c == 200 and g1["gates"]["gate1"]["decision"] == "confirmed"

    c, g2 = _req(port, "/api/meta/gate_decide", {"run_id": rid, "gate": "gate2", "decision": "confirmed", "note": "L2 换型"})
    assert c == 200 and g2["gates"]["gate2"]["decision"] == "confirmed"

    # 3) Gate 3 硬护栏：缺 DIALux 实测时禁止签发 compliance_verified
    c, g3_deny = _req(port, "/api/meta/gate_decide", {"run_id": rid, "gate": "gate3", "decision": "compliance_verified"})
    assert c == 400 and g3_deny["compliance_verified"] is False
    assert g3_deny["code"] == "missing_dialux_measured"

    # 仅允许 draft_unverified_only 存档
    c, g3_draft = _req(port, "/api/meta/gate_decide", {"run_id": rid, "gate": "gate3", "decision": "draft_unverified_only"})
    assert c == 200 and g3_draft["compliance_verified"] is False

    # 4) 补齐 DIALux 实测 report.json 后允许签发并可沉淀经验至 lessons_ledger.json
    (art / "report.json").write_text(json.dumps({"avg_lx": 342.0, "u0": 0.71}), encoding="utf-8")
    c, g3_ok = _req(
        port,
        "/api/meta/gate_decide",
        {
            "run_id": rid,
            "gate": "gate3",
            "decision": "compliance_verified",
            "record_lesson": {
                "category": "user_preference",
                "title": "旧版会议室复核通过",
                "content": "实测 342 lx / U0=0.71。",
                "tags": {"room_type": "会议室"},
            },
        },
    )
    assert c == 200 and g3_ok["compliance_verified"] is True and g3_ok["has_dialux_measured"] is True
    assert (base / "memory" / "lessons_ledger.json").is_file()


def test_v160_ui_ids_and_active_py_under_800_lines() -> None:
    ui = (STANDALONE / "ui.html").read_text(encoding="utf-8-sig")
    for eid in (
        "btn-meta-open",
        "meta-drawer",
        "meta-tab-g1",
        "meta-tab-g2",
        "meta-tab-g3",
        "meta-tab-mem",
        "meta-g1-load",
        "meta-g1-strategy",
        "meta-g1-confirm",
        "meta-g2-diagnose",
        "meta-g2-correct",
        "meta-g2-confirm",
        "meta-g3-whatif",
        "meta-g3-explain",
        "meta-g3-draft",
        "meta-g3-verify",
        "meta-mem-add",
        "meta-open-g1",
        "meta-open-g2",
        "meta-open-g3",
    ):
        assert f'id="{eid}"' in ui, f"ui.html 缺少 #{eid}"

    oversized = [
        f"{p.name}:{len(p.read_text(encoding='utf-8').splitlines())}"
        for p in sorted(STANDALONE.glob("*.py"))
        if p.name != "app_tk.py" and len(p.read_text(encoding="utf-8").splitlines()) > 800
    ]
    assert not oversized, f"服务端模块超 800 行: {oversized}"


def test_three_viewports_light_dark_meta_drawer_no_overflow() -> None:
    edge = _find_edge()
    if edge is None:
        pytest.skip("Edge unavailable")

    ui_src = (STANDALONE / "ui.html").read_text(encoding="utf-8-sig")
    probe_js = """
<script>
window.addEventListener('DOMContentLoaded', () => {
  const params = new URLSearchParams(location.search);
  if (params.get('theme') === 'dark') document.documentElement.setAttribute('data-theme', 'dark');
  if (params.get('open_meta') === '1') {
    const d = document.getElementById('meta-drawer');
    if (d) d.hidden = false;
  }
  setTimeout(() => {
    const sb = document.getElementById('statusbar')?.getBoundingClientRect();
    const md = document.getElementById('meta-drawer')?.getBoundingClientRect();
    const btn = document.getElementById('meta-g1-confirm');
    const btnColor = btn ? getComputedStyle(btn).color : '';
    const out = {
      vw: document.documentElement.clientWidth,
      docSW: document.documentElement.scrollWidth,
      sbTop: sb ? Math.round(sb.top) : null,
      mdBottom: md ? Math.round(md.bottom) : null,
      mdRight: md ? Math.round(md.right) : null,
      btnColor,
    };
    const el = document.createElement('pre');
    el.id = '__gs_v160_probe';
    el.textContent = 'GSV160' + JSON.stringify(out) + 'ENDGSV160';
    document.body.appendChild(el);
  }, 150);
});
</script></body>
"""
    with tempfile.TemporaryDirectory() as d:
        probed = Path(d) / "ui_probe.html"
        probed.write_text(ui_src.replace("</body>", probe_js), encoding="utf-8")
        for w, h in ((1280, 720), (1366, 768), (1280, 880)):
            for theme in ("light", "dark"):
                url = f"{probed.as_uri()}?theme={theme}&open_meta=1"
                r = subprocess.run(
                    [
                        str(edge),
                        "--headless=new",
                        "--disable-gpu",
                        "--no-sandbox",
                        f"--window-size={w},{h}",
                        "--virtual-time-budget=2000",
                        "--dump-dom",
                        url,
                    ],
                    capture_output=True,
                    text=True,
                )
                assert r.returncode == 0, r.stderr
                m = re.search(r"GSV160(\{.*?\})ENDGSV160", r.stdout)
                assert m, f"missing probe output for {w}x{h} {theme}"
                data = json.loads(m.group(1))
                assert data["docSW"] <= data["vw"], f"横向溢出 {w}x{h} {theme}: {data}"
                assert data["mdBottom"] <= data["sbTop"], f"底栏遮挡 {w}x{h} {theme}: {data}"
                if theme == "dark":
                    assert data["btnColor"] == "rgb(45, 45, 45)", f"暗色主按钮对比度 token 漂移: {data}"
