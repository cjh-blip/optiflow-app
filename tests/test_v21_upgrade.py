# -*- coding: utf-8 -*-
"""光枢 v2.1.0 全特性端到端验证套件（真 HTTP Socket + 绕过系统代理 + CLI + 交付套件）。"""
from __future__ import annotations

import hashlib
import http.cookiejar
import json
import os
import re
import subprocess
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
    """绕过本机系统代理（127.0.0.1:7890）的测试 HTTP 客户端。"""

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
            with self.opener.open(req, timeout=45) as resp:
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
def v21_server(tmp_path: Path, monkeypatch):
    import app
    import app_collab

    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app.core, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "TOKEN", "")
    monkeypatch.setattr(app, "_PLATFORM", None)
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
        app._PLATFORM = None


def test_v21_projects_create_switch_rename_and_filter_runs(v21_server) -> None:
    base, _ = v21_server
    c = _Client()

    # 1) 初始默认工程
    st, data = c.request_json(f"{base}/api/agent/projects")
    assert st == 200 and data["ok"] is True
    assert data["active_project_id"] == "default"
    assert any(p["id"] == "default" for p in data["projects"])

    # 2) 创建新工程并自动设为活跃
    st_c, created = c.request_json(
        f"{base}/api/agent/projects",
        method="POST",
        body={"action": "create", "name": "研发楼 A 区"},
    )
    assert st_c == 200 and created["ok"] is True
    proj_id = created["project"]["id"]
    assert proj_id.startswith("proj-")
    assert created["active_project_id"] == proj_id

    # 3) 重命名新工程
    st_r, renamed = c.request_json(
        f"{base}/api/agent/projects",
        method="POST",
        body={"action": "rename", "project_id": proj_id, "name": "研发楼 A 区照明"},
    )
    assert st_r == 200 and renamed["ok"] is True
    assert renamed["project"]["name"] == "研发楼 A 区照明"

    # 4) 在新工程下执行一次智能体建房任务
    st_t1, turn1 = c.request_json(
        f"{base}/api/agent/turn",
        method="POST",
        body={"message": "6x5 办公室 500 lx", "scenario": "room3d", "project_id": proj_id},
    )
    assert st_t1 == 200 and turn1["ok"] is True
    rid1 = turn1["run_id"]
    assert turn1["project_id"] == proj_id
    assert turn1["snapshot"]["project_id"] == proj_id

    # 5) 切回默认工程并执行另一任务
    st_s, switched = c.request_json(
        f"{base}/api/agent/projects",
        method="POST",
        body={"action": "select", "project_id": "default"},
    )
    assert st_s == 200 and switched["active_project_id"] == "default"

    st_t2, turn2 = c.request_json(
        f"{base}/api/agent/turn",
        method="POST",
        body={"message": "8x6 会议室 300 lx", "scenario": "room3d"},
    )
    assert st_t2 == 200 and turn2["ok"] is True
    rid2 = turn2["run_id"]
    assert turn2["project_id"] == "default"

    # 6) 按 project_id 过滤 runs
    st_f1, runs_p1 = c.request_json(f"{base}/api/agent/runs?project_id={proj_id}")
    assert st_f1 == 200 and runs_p1["ok"] is True
    ids_p1 = {r["run_id"] for r in runs_p1["runs"]}
    assert rid1 in ids_p1 and rid2 not in ids_p1

    st_f0, runs_def = c.request_json(f"{base}/api/agent/runs?project_id=default")
    assert st_f0 == 200 and runs_def["ok"] is True
    ids_def = {r["run_id"] for r in runs_def["runs"]}
    assert rid2 in ids_def and rid1 not in ids_def

    st_all, runs_all = c.request_json(f"{base}/api/agent/runs?project_id=all")
    assert st_all == 200 and {rid1, rid2}.issubset({r["run_id"] for r in runs_all["runs"]})

    # 7) 工程 run_count 计数精确
    st_p2, proj_after = c.request_json(f"{base}/api/agent/projects")
    assert st_p2 == 200
    counts = {p["id"]: p["run_count"] for p in proj_after["projects"]}
    assert counts[proj_id] == 1
    assert counts["default"] == 1

    # 8) 错误处理校验
    st_bad, _ = c.request_json(f"{base}/api/agent/projects", method="POST", body={"action": "create", "name": "   "})
    assert st_bad == 400
    st_nf, _ = c.request_json(f"{base}/api/agent/projects", method="POST", body={"action": "select", "project_id": "proj-nonexist"})
    assert st_nf == 404


def test_v21_ai_presets_returns_all_seven(v21_server) -> None:
    base, _ = v21_server
    c = _Client()
    st, data = c.request_json(f"{base}/api/ai/presets")
    assert st == 200 and data["ok"] is True
    presets = data["presets"]
    expected_ids = ["magpie", "deepseek", "qwen", "openai", "gemini", "ollama", "custom"]
    got_ids = [p["id"] for p in presets]
    assert got_ids[:7] == expected_ids

    by_id = {p["id"]: p for p in presets}
    for pid in expected_ids:
        item = by_id[pid]
        for key in ("id", "label", "provider", "base_url", "model", "description", "needs_key"):
            assert key in item, f"preset {pid} missing field {key}"

    assert "127.0.0.1:3425" in by_id["magpie"]["base_url"]
    assert by_id["magpie"]["needs_key"] is False
    assert "127.0.0.1:11434" in by_id["ollama"]["base_url"]
    assert by_id["ollama"]["needs_key"] is False
    assert by_id["gemini"]["provider"] == "gemini"
    for cloud_id in ("deepseek", "qwen", "openai", "gemini", "custom"):
        assert by_id[cloud_id]["needs_key"] is True


def test_v21_stale_conflict_diff_and_force_override_with_human_auth(v21_server) -> None:
    base, _ = v21_server
    ai = _Client(with_cookies=False)
    human = _Client(with_cookies=True)
    human.bootstrap_human(base, "/")

    # 1) 创建两个同槽位提案（目标照度 500 lx vs 650 lx）
    st1, t1 = ai.request_json(
        f"{base}/api/agent/turn",
        method="POST",
        body={"message": "8x6 会议室 500 lx", "scenario": "room3d"},
    )
    assert st1 == 200 and t1["ok"] is True
    rid = t1["run_id"]
    p1 = t1["proposal"]
    assert p1 and p1["status"] == "pending"

    st2, t2 = ai.request_json(
        f"{base}/api/agent/turn",
        method="POST",
        body={"run_id": rid, "message": "照度提到 650 lx", "params": {"target_lux": 650}},
    )
    assert st2 == 200 and t2["ok"] is True
    p2 = t2["proposal"]
    assert p2 and p2["proposal_id"] != p1["proposal_id"]

    # 2) 人类先接受 p2，推进版本至 r1
    st_ok, res_ok = human.request_json(
        f"{base}/api/agent/approve",
        method="POST",
        body={
            "proposal_id": p2["proposal_id"],
            "expected_revision": p2["base_rev"],
            "run_id": rid,
            "action": "accept",
        },
    )
    assert st_ok == 200 and res_ok["accepted"] is True
    assert res_ok["new_rev"] == 1

    # 3) 人类尝试接受过期提案 p1（不带 force_override）-> 409 STALE_CONFLICT + diff_rows
    st_409, res_409 = human.request_json(
        f"{base}/api/agent/approve",
        method="POST",
        body={
            "proposal_id": p1["proposal_id"],
            "expected_revision": p1["base_rev"],
            "run_id": rid,
            "action": "accept",
        },
    )
    assert st_409 == 409
    assert res_409["ok"] is False
    assert res_409["code"] == "STALE_CONFLICT"
    assert isinstance(res_409.get("current_state"), dict)
    assert isinstance(res_409.get("proposal_patch"), dict)
    diff_rows = res_409.get("diff_rows")
    assert isinstance(diff_rows, list) and len(diff_rows) > 0
    for row in diff_rows:
        assert {"field", "current", "proposed"}.issubset(row.keys())
    assert res_409["expected_rev"] == p1["base_rev"]
    assert res_409["actual_rev"] == 1

    # 4) 安全红线：无人类凭证即使传 force_override=True 仍必须返回 401
    st_401, res_401 = ai.request_json(
        f"{base}/api/agent/approve",
        method="POST",
        body={
            "proposal_id": p1["proposal_id"],
            "expected_revision": p1["base_rev"],
            "run_id": rid,
            "action": "accept",
            "force_override": True,
        },
    )
    assert st_401 == 401 and res_401["code"] == "HUMAN_AUTH_REQUIRED"

    st_401_compat, res_401_compat = ai.request_json(
        f"{base}/api/proposals/{p1['proposal_id']}/accept",
        method="POST",
        body={"expected_base_rev": p1["base_rev"], "force_override": True},
    )
    assert st_401_compat == 401 and res_401_compat["code"] == "HUMAN_AUTH_REQUIRED"

    # 5) 人类 Cookie+CSRF 携带 force_override=True 强制覆盖成功并推进至 r2
    st_force, res_force = human.request_json(
        f"{base}/api/agent/approve",
        method="POST",
        body={
            "proposal_id": p1["proposal_id"],
            "expected_revision": p1["base_rev"],
            "run_id": rid,
            "action": "accept",
            "force_override": True,
        },
    )
    assert st_force == 200 and res_force["ok"] is True
    assert res_force["accepted"] is True
    assert res_force["forced_override"] is True
    assert res_force["new_rev"] == 2
    assert res_force["new_rev_label"] == "r2"


def test_v21_ui_v2_theme_ids_and_node_syntax(tmp_path: Path) -> None:
    for fname in ("app_agent.py", "app_collab.py", "app_http.py"):
        lines = (SA / fname).read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 800, f"{fname} exceeds 800 lines ({len(lines)})"

    html_text = (SA / "ui_v2.html").read_text(encoding="utf-8")
    assert html_text.count("<style>") == 1
    assert html_text.count("<script>") == 1
    from version import VERSION as APP_VERSION

    assert f"光枢 v{APP_VERSION}" in html_text

    # 零外链校验
    for banned in ("cdn.jsdelivr.net", "unpkg.com", "cdnjs.cloudflare.com", "fonts.googleapis.com"):
        assert banned not in html_text, f"ui_v2.html must not reference external CDN: {banned}"

    # 暖纸光学主题令牌（浅色 + 暗夜）+ 内联透镜 SVG
    for token in ("#F6F4EF", "#1F1E1C", "#C24824", "#161513", "#EA7A54", "<svg"):
        assert token in html_text, f"ui_v2.html missing warm-paper/brand token: {token}"

    # v2.1.0 新增控件 ID
    v21_ids = (
        "projectBar",
        "projectSelect",
        "btnNewProject",
        "presetChips",
        "presetDesc",
        "conflictMask",
        "conflictDiffBody",
        "chkForceOverride",
        "btnConfirmOverride",
        "mcpPanel",
        "btnCopyCliCmd",
    )
    for eid in v21_ids:
        assert f'id="{eid}"' in html_text, f"ui_v2.html missing v2.1 ID #{eid}"

    # v2.0.x 向后兼容 ID
    compat_ids = (
        "heroView",
        "workspace",
        "agentStream",
        "canvasTabs",
        "plan2dCard",
        "heatCard",
        "room3dCard",
        "ugrCard",
        "compareGrid",
        "reportSheet",
        "cmdMask",
        "linkLegacy",
    )
    for eid in compat_ids:
        assert f'id="{eid}"' in html_text, f"ui_v2.html missing compat ID #{eid}"

    # Node.js 语法门禁
    js = html_text.split("<script>", 1)[1].split("</script>", 1)[0]
    js_file = tmp_path / "ui_v2_v21.js"
    js_file.write_text(js, encoding="utf-8")
    proc = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"node --check failed:\n{proc.stderr}"


def test_v21_guangshu_cli_describe_overview_and_cmd_wrapper(tmp_path: Path) -> None:
    cli_py = SA / "guangshu_cli.py"
    cmd_bat = SA / "guangshu.cmd"
    assert cli_py.is_file()
    assert cmd_bat.is_file()
    cmd_raw = cmd_bat.read_bytes()
    cmd_raw.decode("ascii")  # 必须是纯 ASCII

    env = dict(os.environ)
    env["GUANGSHU_HOME"] = str(tmp_path)
    env["GUANGSHU_PY"] = sys.executable

    r_desc = subprocess.run(
        [sys.executable, str(cli_py), "describe"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=30,
        check=False,
    )
    assert r_desc.returncode == 0, r_desc.stderr
    desc = json.loads(r_desc.stdout)
    assert desc["ok"] is True
    assert desc["product"] == "guangshu"
    from version import VERSION as APP_VERSION

    assert desc["version"] == APP_VERSION
    assert desc["approval_policy"] == "PROPOSE_ONLY"
    catalog = desc.get("catalog") or {}
    assert isinstance(catalog.get("tools"), list) and len(catalog["tools"]) >= 20
    assert int(catalog.get("count") or 0) == len(catalog["tools"])

    r_ov = subprocess.run(
        [sys.executable, str(cli_py), "overview"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=30,
        check=False,
    )
    assert r_ov.returncode == 0, r_ov.stderr
    ov = json.loads(r_ov.stdout)
    assert ov["ok"] is True
    from version import VERSION as APP_VERSION

    assert ov["version"] == APP_VERSION
    assert ov["active_project_id"] == "default"
    assert isinstance(ov.get("projects"), list) and len(ov["projects"]) >= 1
    assert isinstance(ov.get("recent_runs"), list)
    assert isinstance(ov.get("pending_proposals"), list)

    r_props = subprocess.run(
        [sys.executable, str(cli_py), "proposals", "--status", "pending"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=30,
        check=False,
    )
    assert r_props.returncode == 0, r_props.stderr
    props_out = json.loads(r_props.stdout)
    assert props_out["ok"] is True and isinstance(props_out["proposals"], list)

    # 验证 Windows 批处理包装器 guangshu.cmd
    r_cmd = subprocess.run(
        ["cmd", "/c", str(cmd_bat), "describe"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=30,
        check=False,
    )
    assert r_cmd.returncode == 0, r_cmd.stderr
    cmd_json = json.loads(r_cmd.stdout)
    from version import VERSION as APP_VERSION

    assert cmd_json["ok"] is True and cmd_json["version"] == APP_VERSION


def test_v21_generate_delivery_kit_manual_and_sha256(tmp_path: Path) -> None:
    tool = SA / "tools" / "generate_delivery_kit.py"
    assert tool.is_file()

    fake_zip = tmp_path / "光枢_v2.1.0_win64.zip"
    fake_exe = tmp_path / "光枢_v2.1.0_win64_setup.exe"
    fake_zip.write_bytes(b"PK\x03\x04guangshu-v21-zip-payload" * 64)
    fake_exe.write_bytes(b"MZguangshu-v21-setup-payload" * 64)

    out_dir = tmp_path / "kit_out"
    proc = subprocess.run(
        [
            sys.executable,
            str(tool),
            "--version",
            "2.1.0",
            "--commit",
            "abc1234",
            "--out-dir",
            str(out_dir),
            "--files",
            str(fake_zip),
            str(fake_exe),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["ok"] is True
    assert summary["artifact_count"] == 3

    manual_path = out_dir / "光枢使用说明.html"
    manifest_path = out_dir / "交付校验.json"
    assert manual_path.is_file()
    assert manifest_path.is_file()

    manual_html = manual_path.read_text(encoding="utf-8")
    for needle in (
        "Content-Security-Policy",
        "#F6F4EF",
        "#1F1E1C",
        "#C24824",
        "@media print",
        "prefers-color-scheme: dark",
        "<svg",
        "2.1.0",
        "abc1234",
        "Get-FileHash",
        "STALE_CONFLICT",
        "guangshu.cmd",
    ):
        assert needle in manual_html, f"光枢使用说明.html missing {needle}"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["product"] == "光枢"
    assert manifest["version"] == "2.1.0"
    assert manifest["build_commit"] == "abc1234"
    assert manifest["generated_at"]

    by_name = {a["filename"]: a for a in manifest["artifacts"]}
    assert set(by_name.keys()) == {
        fake_zip.name,
        fake_exe.name,
        "光枢使用说明.html",
    }

    for path_obj in (fake_zip, fake_exe, manual_path):
        entry = by_name[path_obj.name]
        expected_bytes = path_obj.stat().st_size
        expected_sha = hashlib.sha256(path_obj.read_bytes()).hexdigest()
        assert entry["bytes"] == expected_bytes
        assert entry["sha256"] == expected_sha
