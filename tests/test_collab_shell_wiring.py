# -*- coding: utf-8 -*-
"""optiflow-app 桌面壳协作外壳接线端到端测试（Phase 1–3，真 socket + 绕过系统代理）。"""
from __future__ import annotations

import http.cookiejar
import json
import re
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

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

    def open_raw(
        self,
        url: str,
        *,
        method: str = "GET",
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, bytes, Any]:
        req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
        try:
            with self.opener.open(req, timeout=20) as resp:
                return resp.status, resp.read(), resp.headers
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), exc.headers

    def request_json(
        self,
        url: str,
        *,
        method: str = "GET",
        body: dict[str, Any] | None = None,
        include_csrf: bool = True,
    ) -> tuple[int, dict[str, Any]]:
        hdrs: dict[str, str] = {}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        if include_csrf and self.csrf:
            hdrs["X-OptiFlow-Human-Token"] = self.csrf
        st, raw, _ = self.open_raw(url, method=method, data=data, headers=hdrs)
        return st, json.loads(raw.decode("utf-8")) if raw else {}

    def bootstrap_human(self, base: str) -> str:
        st, raw, hdrs = self.open_raw(f"{base}/")
        assert st == 200
        set_cookie = hdrs.get("Set-Cookie") or ""
        assert "optiflow_human_session=" in set_cookie
        assert "HttpOnly" in set_cookie
        assert "SameSite=Strict" in set_cookie
        m = _CSRF_RE.search(raw.decode("utf-8"))
        assert m, "GET / must inject window.__OPTIFLOW_HUMAN_TOKEN__"
        self.csrf = json.loads(m.group(1))
        return self.csrf


@pytest.fixture()
def shell_server(tmp_path: Path, monkeypatch):
    import app
    import app_collab

    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "TOKEN", "")
    app_collab.reset_shutdown_event()
    # 写一份带 api_key 的 ai_config.json 验证脱敏
    (tmp_path / "ai_config.json").write_text(
        json.dumps({"provider": "gemini", "model": "gemini-helium", "api_key": "AIza-SECRET-VALUE-9999"}),
        encoding="utf-8",
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{port}", tmp_path, app_collab
    finally:
        app_collab.signal_shutdown()
        server.shutdown()
        server.server_close()
        t.join(timeout=5)


def test_collab_drawer_static_guards() -> None:
    collab_py = SA / "app_collab.py"
    http_py = SA / "app_http.py"
    assert len(collab_py.read_text(encoding="utf-8").splitlines()) <= 800
    assert len(http_py.read_text(encoding="utf-8").splitlines()) <= 800

    ui_html = (SA / "ui.html").read_text(encoding="utf-8-sig")
    for eid in (
        "settings-open-collab",
        "collab-drawer",
        "collab-tab-stream",
        "collab-tab-connect",
        "collab-sse-status",
        "collab-sse-log",
        "collab-slots-bar",
        "collab-proposal-list",
        "collab-mcp-json",
        "collab-tool-list",
        "collab-cmd-run",
    ):
        assert f'id="{eid}"' in ui_html, f"ui.html missing #{eid}"


def test_shell_collab_full_flow(shell_server) -> None:
    base, tmp_path, app_collab = shell_server
    ai = _Client(with_cookies=False)
    human = _Client(with_cookies=True)

    # Phase 1: run asset isolation + security headers + traversal guard
    _, asset_store, _ = app_collab._stores()
    svg_a = b"<svg xmlns='urn:test'><text>shell-a</text></svg>"
    svg_b = b"<svg xmlns='urn:test'><text>shell-b</text></svg>"
    asset_store.write_asset("run-a", "isolux", svg_a, suffix=".svg", kind="isolux")
    asset_store.write_asset("run-b", "isolux", svg_b, suffix=".svg", kind="isolux")

    st, ls_a = ai.request_json(f"{base}/api/runs/run-a/assets")
    assert st == 200 and ls_a["ok"] is True
    assert {a["key"] for a in ls_a["assets"]} == {"isolux"}

    st, body, hdrs = ai.open_raw(f"{base}/api/runs/run-a/assets/isolux")
    assert st == 200 and body == svg_a
    assert hdrs.get("content-type", "").startswith("image/svg+xml")
    assert hdrs.get("x-content-type-options") == "nosniff"
    assert hdrs.get("content-security-policy") == "sandbox"

    st, _, _ = ai.open_raw(f"{base}/api/runs/run-a/assets/..%2f..%2fevil")
    assert st == 404

    # Phase 2: proposals (PROPOSE_ONLY), forged caller -> 401, rN lock, multi-room, undo
    st, pa1 = ai.request_json(
        f"{base}/api/proposals",
        method="POST",
        body={"room_id": "A", "title": "A1", "patch": {"target_lux": 500}},
    )
    assert st == 201 and pa1["slot_key"] == "room:A"
    st, pa2 = ai.request_json(
        f"{base}/api/proposals",
        method="POST",
        body={"room_id": "A", "title": "A2", "patch": {"target_lux": 600}},
    )
    assert st == 201
    st, pb1 = ai.request_json(
        f"{base}/api/proposals",
        method="POST",
        body={"room_id": "B", "title": "B1", "patch": {"target_lux": 300}},
    )
    assert st == 201 and pb1["slot_key"] == "room:B"

    for method, path, body in (
        ("POST", f"/api/proposals/{pa1['proposal_id']}/accept", {"caller": "web_ui"}),
        ("POST", f"/api/proposals/{pa2['proposal_id']}/reject", {"caller": "web_ui"}),
        ("POST", "/api/proposals/undo", {"slot_key": "room:A", "caller": "web_ui"}),
        ("GET", "/api/collab/settings", None),
    ):
        st, err = ai.request_json(f"{base}{path}", method=method, body=body)
        assert st == 401 and err.get("code") == "HUMAN_AUTH_REQUIRED", f"{method} {path}: {st} {err}"

    human.bootstrap_human(base)

    # Masked settings
    st, cfg = human.request_json(f"{base}/api/collab/settings")
    assert st == 200 and cfg["has_api_key"] is True
    assert "AIza-SECRET-VALUE-9999" not in json.dumps(cfg)

    # Accept A1 -> r1, stale A2 -> 409, B1 -> r1 unaffected, undo A -> r0
    st, acc = human.request_json(
        f"{base}/api/proposals/{pa1['proposal_id']}/accept",
        method="POST",
        body={"expected_base_rev": 0},
    )
    assert st == 200 and acc["new_rev"] == 1

    st, conflict = human.request_json(
        f"{base}/api/proposals/{pa2['proposal_id']}/accept",
        method="POST",
        body={"expected_base_rev": 0},
    )
    assert st == 409 and conflict["code"] == "STALE_CONFLICT"

    st, acc_b = human.request_json(
        f"{base}/api/proposals/{pb1['proposal_id']}/accept",
        method="POST",
        body={"expected_base_rev": 0},
    )
    assert st == 200 and acc_b["new_rev"] == 1

    st, undone = human.request_json(
        f"{base}/api/proposals/undo",
        method="POST",
        body={"slot_key": "room:A"},
    )
    assert st == 200 and undone["rev"] == 0

    # SSE once=1 delivers emitted proposal events
    st, raw_sse, sse_hdrs = ai.open_raw(f"{base}/api/events?once=1&since=0")
    assert st == 200 and sse_hdrs.get("content-type", "").startswith("text/event-stream")
    sse_text = raw_sse.decode("utf-8")
    assert "proposal.created" in sse_text
    assert "proposal.accepted" in sse_text
    assert "proposal.undone" in sse_text

    # Phase 3: dynamic AI connect & command call gating
    st, conn = ai.request_json(f"{base}/api/ai-connect")
    assert st == 200 and conn["ok"] is True
    assert "mcpServers" in conn["mcp_config"]
    assert conn["catalog"]["count"] == len(conn["catalog"]["tools"]) > 0
    assert "tools/list" in conn["skill_md"]

    st, ro = ai.request_json(
        f"{base}/api/commands/call",
        method="POST",
        body={"command": "service.capabilities", "params": {}},
    )
    assert st == 200 and ro["ok"] is True

    st, deny = ai.request_json(
        f"{base}/api/commands/call",
        method="POST",
        body={"command": "workflow.start_parse", "params": {}},
    )
    assert st == 401 and deny["code"] == "HUMAN_AUTH_REQUIRED"
