# -*- coding: utf-8 -*-
"""光枢 v2.0.0 AI 原生三栏智能体工作台端到端测试（真 socket + 绕过系统代理）。"""
from __future__ import annotations

import base64
import http.cookiejar
import json
import re
import subprocess
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SA = ROOT / "standalone"
if str(SA) not in sys.path:
    sys.path.insert(0, str(SA))

_CSRF_RE = re.compile(r"window\.__OPTIFLOW_HUMAN_TOKEN__\s*=\s*(\"[^\"]+\")")


class _Client:
    def __init__(self, *, with_cookies: bool = False) -> None:
        handlers: list[Any] = [urllib.request.ProxyHandler({})]
        if with_cookies:
            self.jar = http.cookiejar.CookieJar()
            handlers.append(urllib.request.HTTPCookieProcessor(self.jar))
        else:
            self.jar = None
        self.opener = urllib.request.build_opener(*handlers)
        self.csrf: str | None = None

    def open_raw(self, url: str, *, method: str = "GET", data: bytes | None = None,
                 headers: dict[str, str] | None = None) -> tuple[int, bytes, Any]:
        req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
        try:
            with self.opener.open(req, timeout=45) as resp:
                return resp.status, resp.read(), resp.headers
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), exc.headers

    def request_json(self, url: str, *, method: str = "GET", body: dict[str, Any] | None = None,
                     include_csrf: bool = True) -> tuple[int, dict[str, Any]]:
        hdrs: dict[str, str] = {}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        if include_csrf and self.csrf:
            hdrs["X-OptiFlow-Human-Token"] = self.csrf
        st, raw, _ = self.open_raw(url, method=method, data=data, headers=hdrs)
        return st, json.loads(raw.decode("utf-8")) if raw else {}

    def bootstrap_human(self, base: str, path: str = "/") -> str:
        st, raw, hdrs = self.open_raw(f"{base}{path}")
        assert st == 200
        set_cookie = hdrs.get("Set-Cookie") or ""
        assert "optiflow_human_session=" in set_cookie
        assert "HttpOnly" in set_cookie
        assert "SameSite=Strict" in set_cookie
        text = raw.decode("utf-8")
        m = _CSRF_RE.search(text)
        assert m, f"GET {path} must inject window.__OPTIFLOW_HUMAN_TOKEN__"
        self.csrf = json.loads(m.group(1))
        return text


@pytest.fixture()
def v2_server(tmp_path: Path, monkeypatch):
    import app
    import app_collab

    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "TOKEN", "")
    dc_repo = Path(r"D:\dev\dialux-compiler")
    if dc_repo.is_dir():
        monkeypatch.setattr(app.core, "REPO", dc_repo)
    app_collab.reset_shutdown_event()
    server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{port}", tmp_path
    finally:
        app_collab.signal_shutdown()
        server.shutdown()
        server.server_close()
        t.join(timeout=5)


def test_v2_static_guards_and_js_syntax(tmp_path: Path) -> None:
    agent_py = SA / "app_agent.py"
    collab_py = SA / "app_collab.py"
    http_py = SA / "app_http.py"
    assert len(agent_py.read_text(encoding="utf-8").splitlines()) <= 800
    assert len(collab_py.read_text(encoding="utf-8").splitlines()) <= 800
    assert len(http_py.read_text(encoding="utf-8").splitlines()) <= 800

    ui_v2 = (SA / "ui_v2.html").read_text(encoding="utf-8")
    assert ui_v2.count("<script>") == 1
    js = ui_v2.split("<script>", 1)[1].split("</script>", 1)[0]
    js_file = tmp_path / "ui_v2.js"
    js_file.write_text(js, encoding="utf-8")
    r = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    for eid in ("heroView", "workspace", "agentStream", "canvasTabs", "plan2dCard", "heatCard", "room3dCard", "ugrCard", "compareGrid", "reportSheet", "cmdMask"):
        assert f'id="{eid}"' in ui_v2, f"ui_v2.html missing #{eid}"


def test_v2_index_vs_legacy_routing(v2_server) -> None:
    from version import VERSION as APP_VERSION

    base, _ = v2_server
    c = _Client(with_cookies=True)
    html_v2 = c.bootstrap_human(base, "/")
    assert f"光枢 v{APP_VERSION}" in html_v2
    assert 'id="heroView"' in html_v2
    assert 'id="gs-back-to-v2"' not in html_v2

    html_v2_alt = c.bootstrap_human(base, "/v2")
    assert 'id="heroView"' in html_v2_alt

    html_legacy = c.bootstrap_human(base, "/?legacy=1")
    assert 'id="collab-drawer"' in html_legacy
    assert 'id="heroView"' not in html_legacy
    assert 'id="gs-back-to-v2"' in html_legacy
    assert "返回 v2.0 智能体" in html_legacy

    html_legacy_path = c.bootstrap_human(base, "/legacy")
    assert 'id="collab-drawer"' in html_legacy_path
    assert 'id="gs-back-to-v2"' in html_legacy_path

    # 磁盘原文件保持零污染
    disk_legacy = (SA / "ui.html").read_text(encoding="utf-8-sig")
    assert 'id="gs-back-to-v2"' not in disk_legacy


def test_v2_upload_validation(v2_server) -> None:
    base, _ = v2_server
    c = _Client()
    b64 = base64.b64encode(b"0\nSECTION\n2\nHEADER\n0\nENDSEC\n0\nEOF\n").decode("ascii")
    st, data = c.request_json(f"{base}/api/upload", method="POST", body={
        "filename": "../evil/test_plan.dxf", "content_base64": b64,
    })
    assert st == 200 and data["ok"] is True
    assert ".." not in data["filename"]
    assert data["ext"] == ".dxf"
    assert Path(data["path"]).is_file()

    st_bad, _ = c.request_json(f"{base}/api/upload", method="POST", body={
        "filename": "malware.exe", "content_base64": b64,
    })
    assert st_bad == 400


def test_v2_agent_room3d_cad_and_human_approve_flow(v2_server) -> None:
    base, _ = v2_server
    ai = _Client(with_cookies=False)
    human = _Client(with_cookies=True)
    human.bootstrap_human(base, "/")

    # 1) 无图纸 3D 参数化建房全链
    st, turn = ai.request_json(f"{base}/api/agent/turn", method="POST", body={
        "message": "8x6 会议室 500 lx 一键设计", "scenario": "room3d",
    })
    assert st == 200 and turn["ok"] is True
    rid = turn["run_id"]
    assert rid
    assert turn["auto_view"] == "room3d"
    snap = turn["snapshot"]
    assert snap["assets"].get("overlay_svg")
    assert snap["assets"].get("room3d_url") == f"/room3d/?run_id={rid}"
    prop = turn["proposal"]
    assert prop and prop["status"] == "pending"

    # 2) 追问微调参数
    st_t, turn2 = ai.request_json(f"{base}/api/agent/turn", method="POST", body={
        "run_id": rid, "message": "照度提到 600 lx", "params": {"target_lux": 600},
    })
    assert st_t == 200 and turn2["ok"] is True
    prop2 = turn2["proposal"]
    assert prop2["proposal_id"] != prop["proposal_id"]

    # 3) 历史列表与单任务恢复
    st_l, runs_res = ai.request_json(f"{base}/api/agent/runs")
    assert st_l == 200 and any(r["run_id"] == rid for r in runs_res["runs"])
    st_g, snap_g = ai.request_json(f"{base}/api/agent/run/{rid}")
    assert st_g == 200 and snap_g["run_id"] == rid

    # 4) 审批锁校验：无人类凭证 -> 401
    st_401, res_401 = ai.request_json(f"{base}/api/agent/approve", method="POST", body={
        "proposal_id": prop2["proposal_id"], "expected_revision": prop2["base_rev"], "run_id": rid, "action": "accept",
    })
    assert st_401 == 401 and res_401["code"] == "HUMAN_AUTH_REQUIRED"

    # 5) 人类审批接受 -> 200
    st_ok, res_ok = human.request_json(f"{base}/api/agent/approve", method="POST", body={
        "proposal_id": prop2["proposal_id"], "expected_revision": prop2["base_rev"], "run_id": rid, "action": "dialux_run",
    })
    assert st_ok == 200 and res_ok["accepted"] is True

    # 6) 过期版本再次审批旧提案 -> 409 STALE_CONFLICT
    st_409, res_409 = human.request_json(f"{base}/api/agent/approve", method="POST", body={
        "proposal_id": prop["proposal_id"], "expected_revision": prop["base_rev"], "run_id": rid, "action": "accept",
    })
    assert st_409 == 409 and res_409["code"] == "STALE_CONFLICT"

    # 7) 路径穿越拦截
    st_tr, _, _ = ai.open_raw(f"{base}/api/agent/run/..%2f..%2fsecret")
    assert st_tr == 404

    # 8) CAD 示例图纸全链
    st_c, cad_turn = ai.request_json(f"{base}/api/agent/turn", method="POST", body={
        "message": "使用示例 CAD 一键配光", "scenario": "cad",
    })
    assert st_c == 200 and cad_turn["ok"] is True
    assert cad_turn["snapshot"]["assets"].get("overlay_svg")

    # 9) 国标问答追问（离线兜底）
    st_q, q_res = ai.request_json(f"{base}/api/agent/turn", method="POST", body={
        "run_id": rid, "message": "会议室照度标准和眩光限值是多少？",
    })
    assert st_q == 200 and q_res["ok"] is True and q_res["reply"]
