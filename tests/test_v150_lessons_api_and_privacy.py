# -*- coding: utf-8 -*-
"""v1.5.0 验收测试：/api/meta/lessons CRUD + 打包黑名单防泄漏静态断言。"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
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


def test_meta_lessons_http_crud_and_dispatch_delete(srv, tmp_path: Path) -> None:
    s, base, _ = srv
    port = s.server_address[1]
    import app_routes_ext

    # 1) Create via POST
    c, add_res = _req(
        port,
        "/api/meta/lessons",
        {
            "action": "add",
            "category": "user_preference",
            "title": "会议室偏爱 4000K",
            "content": "避免 6500K 冷白光用于行政会议室。",
            "tags": {"room_type": "会议室"},
            "run_id": "run-demo",
        },
    )
    assert c == 200 and add_res["ok"] is True
    assert add_res["advisory_only"] is True and add_res["hard_filter"] is False
    lid = add_res["entry"]["id"]
    assert (base / "memory" / "lessons_ledger.json").is_file()

    # 2) Query via GET
    qs = urllib.parse.urlencode({"room_type": "会议室"})
    c, q_res = _req(port, f"/api/meta/lessons?{qs}")
    assert c == 200 and q_res["count"] == 1
    assert q_res["advisory_only"] is True and q_res["hard_filter"] is False

    # 3) Pin & Ignore via POST
    c, pin_res = _req(port, "/api/meta/lessons", {"action": "pin", "id": lid})
    assert c == 200 and pin_res["entry"]["pinned"] is True
    c, ign_res = _req(port, "/api/meta/lessons", {"action": "ignore", "id": lid})
    assert c == 200 and ign_res["entry"]["ignored"] is True
    c, q_after = _req(port, f"/api/meta/lessons?{qs}")
    assert c == 200 and q_after["count"] == 0

    # 4) Delete via dispatch_delete + POST action=delete
    captured = {}

    class _FakeHandler:
        path = f"/api/meta/lessons?id={lid}"

        def _json(self, obj, code=200):
            captured["code"] = code
            captured["obj"] = obj

    assert app_routes_ext.dispatch_delete(_FakeHandler()) is True
    assert captured["code"] == 200 and captured["obj"]["deleted_id"] == lid


def _req_method(
    port: int,
    method: str,
    path: str,
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req_headers = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    r = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=data,
        headers=req_headers,
        method=method,
    )
    try:
        with opener.open(r, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            try:
                return resp.status, json.loads(raw)
            except ValueError:
                return resp.status, {"raw": raw}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"raw": raw}


def test_meta_lessons_http_delete_verb_and_auth(srv, monkeypatch: pytest.MonkeyPatch) -> None:
    s, base, app = srv
    port = s.server_address[1]

    # 1) Create via POST then delete via real HTTP DELETE /api/meta/lessons?id=...
    c, add_res = _req(
        port,
        "/api/meta/lessons",
        {
            "action": "add",
            "category": "user_preference",
            "title": "待删除测试条目",
            "content": "验证真实 HTTP DELETE 端到端闭环。",
            "tags": {"room_type": "会议室"},
            "run_id": "run-v171",
        },
    )
    assert c == 200 and add_res["ok"] is True
    lid = add_res["entry"]["id"]

    c, del_res = _req_method(port, "DELETE", f"/api/meta/lessons?id={urllib.parse.quote(lid)}")
    assert c == 200 and del_res["ok"] is True and del_res["deleted_id"] == lid

    c, q_after = _req(port, "/api/meta/lessons")
    assert c == 200 and q_after["count"] == 0

    # 2) Repeat DELETE returns 404 JSON not_found; unknown DELETE route returns 404
    c, del_again = _req_method(port, "DELETE", f"/api/meta/lessons?id={urllib.parse.quote(lid)}")
    assert c == 404 and del_again["code"] == "not_found"

    c, unk = _req_method(port, "DELETE", "/api/meta/nonexistent")
    assert c == 404

    # 3) Auth check when TOKEN is set
    monkeypatch.setattr(app, "TOKEN", "tok-v171")
    c, deny_res = _req_method(port, "DELETE", "/api/meta/lessons?id=any")
    assert c == 401 and deny_res["code"] == "unauthorized"

    auth_h = {"Authorization": "Bearer tok-v171"}
    c, add2 = _req_method(
        port,
        "POST",
        "/api/meta/lessons",
        {
            "action": "add",
            "category": "lamp_performance_note",
            "title": "鉴权删除校验",
            "content": "带 Bearer token 应允许 DELETE。",
        },
        headers=auth_h,
    )
    assert c == 200 and add2["ok"] is True
    lid2 = add2["entry"]["id"]
    c, del2 = _req_method(port, "DELETE", f"/api/meta/lessons?id={urllib.parse.quote(lid2)}", headers=auth_h)
    assert c == 200 and del2["deleted_id"] == lid2
    assert (base / "memory" / "lessons_ledger.json").is_file()


def test_packaging_blacklist_never_bundles_memory_or_user_secrets() -> None:
    """静态断言：打包脚本绝不打入 memory/、ai_config.json、runs/，且记忆不写进仓库源码目录。"""
    build_exe = (ROOT / "build_exe.ps1").read_text(encoding="utf-8")
    build_all = (ROOT / "build_all.ps1").read_text(encoding="utf-8")
    for text in (build_exe, build_all):
        for line in text.splitlines():
            low = line.strip().lower()
            if "--add-data" in low:
                assert "memory" not in low, f"打包脚本禁止包含 memory/: {line}"
                assert "ai_config.json" not in low, f"打包脚本禁止包含 ai_config.json: {line}"
                assert "runs" not in low, f"打包脚本禁止包含 runs/: {line}"

    # 仓库目录内绝不应存在用户记忆账本
    assert not (ROOT / "memory" / "lessons_ledger.json").exists()
    assert not (STANDALONE / "memory" / "lessons_ledger.json").exists()
